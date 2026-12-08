from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, FormView, ListView, UpdateView

from .forms import CollectionForm, CommentForm, ContentReportForm, ContentReportDecisionForm
from .models import Collection, Comment, ContentReport
from .services import (
    CollectionMembershipNotAllowed,
    CommentNotAllowed,
    CommentNotAvailable,
    ContentReportDuplicate,
    ContentReportNotAllowed,
    collection_observation_queryset,
    create_comment,
    create_content_report,
    decide_content_report,
    ContentReportDecisionError,
    delete_comment,
    save_collection,
    update_comment,
)
from apps.observations.selectors import public_observations
from apps.observations.models import Observation


class OwnerCollectionMixin(LoginRequiredMixin):
    def get_queryset(self):
        return Collection.objects.filter(owner=self.request.user)


class CollectionListView(LoginRequiredMixin, ListView):
    template_name = 'engagement/collection_list.html'
    context_object_name = 'collections'
    paginate_by = 10

    def get_queryset(self):
        return Collection.objects.filter(owner=self.request.user).prefetch_related('observations')


class CollectionDetailView(OwnerCollectionMixin, DetailView):
    template_name = 'engagement/collection_detail.html'
    context_object_name = 'collection'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['observations'] = (
            collection_observation_queryset(self.request.user)
            .filter(collections=self.object)
            .select_related('category')
            .order_by('-observed_at', '-pk')
        )
        return context


class CollectionFormMixin(OwnerCollectionMixin):
    form_class = CollectionForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['owner'] = self.request.user
        return kwargs

    def persist_form(self, form):
        collection = form.save(commit=False)
        if self.request.method == 'POST':
            collection.owner = self.request.user
        return save_collection(
            collection=collection,
            owner=self.request.user,
            observation_ids=form.cleaned_data['observations'].values_list('pk', flat=True),
        )

    def form_valid(self, form):
        try:
            self.object = self.persist_form(form)
        except CollectionMembershipNotAllowed as error:
            form.add_error('observations', error)
            return self.form_invalid(form)
        except IntegrityError:
            form.add_error('name', 'You already have a collection with this name.')
            return self.form_invalid(form)
        messages.success(self.request, 'Collection saved.')
        return HttpResponseRedirect(self.get_success_url())


class CollectionCreateView(CollectionFormMixin, CreateView):
    template_name = 'engagement/collection_form.html'

    def get_success_url(self):
        return reverse('engagement:collection-detail', kwargs={'pk': self.object.pk})


class CollectionUpdateView(CollectionFormMixin, UpdateView):
    template_name = 'engagement/collection_form.html'

    def get_success_url(self):
        return reverse('engagement:collection-detail', kwargs={'pk': self.object.pk})


class CollectionDeleteView(OwnerCollectionMixin, DeleteView):
    template_name = 'engagement/collection_confirm_delete.html'
    context_object_name = 'collection'
    success_url = reverse_lazy('engagement:collection-list')

    def form_valid(self, form):
        with transaction.atomic():
            self.object.delete()
        messages.success(self.request, 'Collection deleted.')
        return HttpResponseRedirect(self.get_success_url())


class CommentCreateView(LoginRequiredMixin, FormView):
    form_class = CommentForm
    template_name = 'observations/public_observation_detail.html'

    def dispatch(self, request, *args, **kwargs):
        self.observation = public_observations().filter(pk=kwargs['observation_pk']).first()
        if self.observation is None:
            raise Http404('This observation is not available for comments.')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        from apps.observations.views import public_observation_detail_context

        context = super().get_context_data(**kwargs)
        context.update(public_observation_detail_context(self.request, self.observation))
        context['comment_form'] = context['form']
        return context

    def form_valid(self, form):
        try:
            create_comment(
                observation_id=self.observation.pk,
                author=self.request.user,
                body=form.cleaned_data['body'],
            )
        except (CommentNotAllowed, CommentNotAvailable):
            raise Http404('This observation is not available for comments.')
        messages.success(self.request, 'Comment posted.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:public-detail', kwargs={'pk': self.observation.pk})


class ContentReportCreateView(LoginRequiredMixin, FormView):
    form_class = ContentReportForm
    template_name = 'engagement/content_report_form.html'

    def dispatch(self, request, *args, **kwargs):
        self.observation = public_observations().filter(pk=kwargs['observation_pk']).first()
        if self.observation is None:
            raise Http404('This observation is not available for reporting.')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['observation'] = self.observation
        return context

    def form_valid(self, form):
        try:
            create_content_report(
                observation_id=self.observation.pk,
                reporter=self.request.user,
                reason=form.cleaned_data['reason'],
                details=form.cleaned_data['details'],
            )
        except ContentReportDuplicate as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        except ContentReportNotAllowed:
            raise Http404('This observation is not available for reporting.')
        messages.success(self.request, 'Thank you. Your report has been submitted.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:public-detail', kwargs={'pk': self.observation.pk})


class ModeratorReportQueueView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = 'engagement.manage_content_reports'
    template_name = 'engagement/moderator_report_queue.html'
    context_object_name = 'reports'
    paginate_by = 10

    def get_queryset(self):
        return ContentReport.objects.select_related('observation__category').order_by('-created_at', '-pk')


class ModeratorReportDetailView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    permission_required = 'engagement.manage_content_reports'
    form_class = ContentReportDecisionForm
    template_name = 'engagement/moderator_report_detail.html'

    def dispatch(self, request, *args, **kwargs):
        self.report = ContentReport.objects.select_related('observation__category').filter(pk=kwargs['pk']).first()
        if self.report is None:
            raise Http404('Report not found.')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['report'] = self.report
        context['can_hide'] = self.request.user.has_perm('observations.moderate_observation_visibility')
        return context

    def form_valid(self, form):
        try:
            decide_content_report(
                report_id=self.report.pk, actor=self.request.user,
                decision=form.cleaned_data['decision'], hide_observation=form.cleaned_data['hide_observation'],
            )
        except ContentReportDecisionError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, 'Report decision recorded.')
        return HttpResponseRedirect(reverse('engagement:moderator-report-queue'))


class CommentUpdateView(LoginRequiredMixin, FormView):
    form_class = CommentForm
    template_name = 'engagement/comment_form.html'

    def dispatch(self, request, *args, **kwargs):
        self.comment = (
            Comment.objects.select_related('observation')
            .filter(
                pk=kwargs['pk'], author=request.user, is_moderated=False,
                observation__status=Observation.Status.VERIFIED, observation__is_hidden=False,
            )
            .first()
        )
        if self.comment is None:
            raise Http404('This comment is not available for editing.')
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['instance'] = self.comment
        return kwargs

    def form_valid(self, form):
        try:
            update_comment(comment_id=self.comment.pk, author=self.request.user, body=form.cleaned_data['body'])
        except (CommentNotAllowed, CommentNotAvailable):
            raise Http404('This comment is not available for editing.')
        messages.success(self.request, 'Comment updated.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:public-detail', kwargs={'pk': self.comment.observation_id})


class CommentDeleteView(LoginRequiredMixin, View):
    http_method_names = ['get', 'head', 'post', 'options']
    template_name = 'engagement/comment_confirm_delete.html'

    def get_object(self):
        comment = Comment.objects.filter(pk=self.kwargs['pk'], author=self.request.user).first()
        if comment is None:
            raise Http404('This comment is not available for deletion.')
        return comment

    def get(self, request, *args, **kwargs):
        return self.render_confirmation(self.get_object())

    head = get

    def render_confirmation(self, comment):
        from django.shortcuts import render

        return render(self.request, self.template_name, {'comment': comment})

    def post(self, request, *args, **kwargs):
        comment = self.get_object()
        try:
            delete_comment(comment_id=comment.pk, author=request.user)
        except (CommentNotAllowed, CommentNotAvailable):
            raise Http404('This comment is not available for deletion.')
        messages.success(request, 'Comment deleted.')
        return HttpResponseRedirect(reverse('observations:public-list'))
