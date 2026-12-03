from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import OBSERVATION_EDITABLE_FIELDS, ObservationCreateForm, ObservationUpdateForm
from .models import Category, Observation
from .selectors import public_observations, public_presentation


class ObservationCreateView(LoginRequiredMixin, CreateView):
    form_class = ObservationCreateForm
    template_name = 'observations/observation_form.html'

    def form_valid(self, form):
        try:
            with transaction.atomic():
                category = Category.objects.select_for_update().get(pk=form.cleaned_data['category'].pk)
                if not category.is_active:
                    form.add_error('category', 'Select an active category.')
                    return self.form_invalid(form)
                self.object = form.save(commit=False)
                self.object.owner = self.request.user
                self.object.status = Observation.Status.DRAFT
                self.object.save()
                form.save_m2m()
        except (IntegrityError, Category.DoesNotExist):
            form.add_error(
                None,
                'We could not save this observation. Please review the details and try again.',
            )
            return self.form_invalid(form)

        messages.success(self.request, 'Your observation draft has been created.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:detail', kwargs={'pk': self.object.pk})


class MyObservationListView(LoginRequiredMixin, ListView):
    template_name = 'observations/my_observation_list.html'
    context_object_name = 'observations'
    paginate_by = 10

    def get_queryset(self):
        queryset = (
            Observation.objects.filter(owner=self.request.user)
            .select_related('category')
            .order_by('-observed_at', '-pk')
        )
        self.selected_category = self.request.GET.get('category', '')
        self.selected_status = self.request.GET.get('status', '')

        if self.selected_category and Category.objects.filter(slug=self.selected_category).exists():
            queryset = queryset.filter(category__slug=self.selected_category)
        else:
            self.selected_category = ''

        valid_statuses = {value for value, _ in Observation.Status.choices}
        if self.selected_status in valid_statuses:
            queryset = queryset.filter(status=self.selected_status)
        else:
            self.selected_status = ''

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        parameters = self.request.GET.copy()
        parameters.pop('page', None)
        context.update(
            {
                'categories': Category.objects.filter(
                    observations__owner=self.request.user,
                ).distinct(),
                'status_choices': Observation.Status.choices,
                'selected_category': self.selected_category,
                'selected_status': self.selected_status,
                'filter_query': parameters.urlencode(),
            }
        )
        return context


class MyObservationDetailView(LoginRequiredMixin, DetailView):
    template_name = 'observations/my_observation_detail.html'
    context_object_name = 'observation'

    def get_queryset(self):
        return (
            Observation.objects.filter(owner=self.request.user)
            .select_related('category')
            .prefetch_related('tags')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_edit'] = self.object.status == Observation.Status.DRAFT
        return context


class ObservationUpdateView(LoginRequiredMixin, UpdateView):
    form_class = ObservationUpdateForm
    template_name = 'observations/observation_update_form.html'

    def get_queryset(self):
        return (
            Observation.objects.filter(owner=self.request.user)
            .select_related('category')
            .prefetch_related('tags')
        )

    def get_object(self, queryset=None):
        observation = super().get_object(queryset)
        if observation.status != Observation.Status.DRAFT:
            raise Http404('This observation is not available for editing.')
        return observation

    def form_valid(self, form):
        updated_observation = form.save(commit=False)
        update_values = {
            field: getattr(updated_observation, field)
            for field in OBSERVATION_EDITABLE_FIELDS
            if field != 'tags'
        }

        try:
            with transaction.atomic():
                category = Category.objects.select_for_update().filter(
                    pk=updated_observation.category_id,
                    is_active=True,
                ).first()
                if category is None:
                    form.add_error('category', 'Select an active category.')
                    return self.form_invalid(form)

                locked_observation = Observation.objects.select_for_update().filter(
                    pk=updated_observation.pk,
                    owner=self.request.user,
                    status=Observation.Status.DRAFT,
                ).first()
                if locked_observation is None:
                    raise Http404('This observation is no longer available for editing.')

                changed = Observation.objects.filter(
                    pk=locked_observation.pk,
                    owner=self.request.user,
                    status=Observation.Status.DRAFT,
                ).update(**update_values, updated_at=timezone.now())
                if not changed:
                    raise Http404('This observation is no longer available for editing.')

                locked_observation.tags.set(form.cleaned_data['tags'])
                self.object = locked_observation
        except IntegrityError:
            form.add_error(
                None,
                'We could not update this observation. Please review the details and try again.',
            )
            return self.form_invalid(form)

        messages.success(self.request, 'Your observation draft has been updated.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:detail', kwargs={'pk': self.object.pk})


class ObservationDeleteView(LoginRequiredMixin, DeleteView):
    template_name = 'observations/observation_confirm_delete.html'
    context_object_name = 'observation'
    success_url = reverse_lazy('observations:my-list')

    def get_queryset(self):
        return Observation.objects.filter(owner=self.request.user, status=Observation.Status.DRAFT)

    def delete(self, request, *args, **kwargs):
        return HttpResponseNotAllowed(['POST'])

    def form_valid(self, form):
        try:
            with transaction.atomic():
                observation = Observation.objects.select_for_update().filter(
                    pk=self.kwargs['pk'],
                    owner=self.request.user,
                    status=Observation.Status.DRAFT,
                ).first()
                if observation is None:
                    raise Http404('This observation is no longer available for deletion.')
                observation.delete()
        except ProtectedError:
            form.add_error(None, 'This draft cannot be deleted because protected records depend on it.')
            return self.form_invalid(form)

        messages.success(self.request, 'Your observation draft has been deleted.')
        return HttpResponseRedirect(self.get_success_url())


class PublicObservationListView(ListView):
    template_name = 'observations/public_observation_list.html'
    context_object_name = 'observations'
    paginate_by = 10

    def get_queryset(self):
        queryset = public_observations().select_related('category').prefetch_related('tags').order_by(
            '-observed_at', '-pk',
        )
        category_slug = self.request.GET.get('category', '')
        self.selected_category = category_slug if Category.objects.filter(slug=category_slug).exists() else ''
        if self.selected_category:
            queryset = queryset.filter(category__slug=self.selected_category)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        parameters = self.request.GET.copy()
        parameters.pop('page', None)
        context['selected_category'] = self.selected_category
        context['categories'] = Category.objects.filter(is_active=True)
        context['filter_query'] = parameters.urlencode()
        return context


class PublicObservationDetailView(DetailView):
    template_name = 'observations/public_observation_detail.html'
    context_object_name = 'observation'

    def get_queryset(self):
        return public_observations().select_related('category').prefetch_related('tags')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['public_observation'] = public_presentation(self.object)
        return context
