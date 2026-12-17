from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.core.paginator import Paginator
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    UpdateView,
)

from apps.media_assets.forms import ObservationImageUploadForm
from apps.media_assets.models import ObservationImage
from apps.media_assets.services import (
    ObservationImageDeletionNotAllowed,
    ObservationImageLimitReached,
    ObservationImageStorageFailure,
    ObservationImageUploadNotAllowed,
    create_observation_image,
    delete_observation_image,
    dispatch_image_processing_on_commit,
)
from apps.media_assets.storage import PrivateMediaKeyError, private_media_storage
from apps.verification.models import VerificationReview
from apps.intelligence.models import IntelligenceAnalysis
from apps.intelligence.tasks import resume_intelligence_analysis_task, start_intelligence_analysis_task

from .forms import (
    OBSERVATION_EDITABLE_FIELDS,
    ObservationCreateForm,
    ObservationDecisionForm,
    IntelligenceReviewDecisionForm,
    ObservationSubmissionForm,
    ObservationUpdateForm,
)
from .models import Category, Observation
from .selectors import public_observations, public_presentation
from .services import (
    ObservationClaimError,
    ObservationClaimInvalid,
    ObservationClaimNotAllowed,
    ObservationDecisionError,
    ObservationArchiveError,
    ObservationArchiveInvalid,
    ObservationArchiveNotAllowed,
    archive_observation,
    can_archive_observation,
    ObservationSubmissionError,
    claim_observation_review,
    decide_observation_review,
    submit_observation,
)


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


class ExpertReviewQueueView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = 'observations.access_review_queue'
    template_name = 'observations/expert_review_queue.html'
    context_object_name = 'observations'
    paginate_by = 10

    def get_queryset(self):
        return (
            Observation.objects.filter(
                status=Observation.Status.SUBMITTED,
                is_hidden=False,
                assigned_expert__isnull=True,
            )
            .exclude(owner=self.request.user)
            .select_related('category')
            .order_by('-observed_at', '-pk')
        )


class ExpertReviewWorkspaceView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = 'observations.access_review_queue'
    template_name = 'observations/expert_review_workspace.html'
    context_object_name = 'observations'
    paginate_by = 10

    def get_queryset(self):
        return (
            Observation.objects.filter(
                assigned_expert=self.request.user,
                status=Observation.Status.UNDER_REVIEW,
                is_hidden=False,
            )
            .select_related('category')
            .order_by('-updated_at', '-pk')
        )


class AssignedExpertReviewMixin(LoginRequiredMixin, PermissionRequiredMixin):
    """Authorize each expert review request against its current assignment."""

    permission_required = (
        'observations.access_review_queue',
        'observations.decide_observation_verification',
    )

    def get_review_observation(self):
        return (
            Observation.objects.filter(
                pk=self.kwargs['pk'],
                assigned_expert=self.request.user,
                status=Observation.Status.UNDER_REVIEW,
                is_hidden=False,
            )
            .exclude(owner=self.request.user)
            .select_related('category')
            .prefetch_related('tags')
            .first()
        )


class ExpertReviewDetailView(AssignedExpertReviewMixin, DetailView):
    """Show non-sensitive observation content and evidence to its expert."""

    template_name = 'observations/expert_review_detail.html'
    context_object_name = 'observation'

    def get_object(self, queryset=None):
        observation = self.get_review_observation()
        if observation is None:
            raise Http404('This observation is not available for review.')
        return observation

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['images'] = self.object.images.all()
        context['intelligence_analyses'] = self.object.intelligence_analyses.order_by('-created_at')[:5]
        return context


class IntelligenceReviewMixin(AssignedExpertReviewMixin):
    def get_observation(self):
        observation = self.get_review_observation()
        if observation is None:
            raise Http404('This observation is not available for review.')
        return observation

    def get_analysis(self):
        analysis = IntelligenceAnalysis.objects.filter(
            workflow_id=self.kwargs['workflow_id'], observation=self.get_observation(),
        ).first()
        if analysis is None:
            raise Http404('This analysis is not available for review.')
        return analysis


class IntelligenceAnalysisStartView(AssignedExpertReviewMixin, View):
    http_method_names = ['post', 'options']

    def post(self, request, *args, **kwargs):
        observation = self.get_review_observation()
        if observation is None:
            raise Http404('This observation is not available for review.')
        start_intelligence_analysis_task.delay(observation.pk)
        messages.success(request, 'Intelligence analysis has been requested.')
        return HttpResponseRedirect(reverse('observations:review-detail', kwargs={'pk': observation.pk}))


class IntelligenceAnalysisDetailView(IntelligenceReviewMixin, DetailView):
    template_name = 'observations/intelligence_analysis_detail.html'
    context_object_name = 'analysis'

    def get_object(self, queryset=None):
        return self.get_analysis()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['observation'] = self.get_observation()
        context['form'] = IntelligenceReviewDecisionForm()
        return context


class IntelligenceAnalysisDecisionView(IntelligenceReviewMixin, View):
    http_method_names = ['post', 'options']

    def post(self, request, *args, **kwargs):
        analysis = self.get_analysis()
        form = IntelligenceReviewDecisionForm(request.POST)
        if not form.is_valid():
            return render(request, 'observations/intelligence_analysis_detail.html', {'analysis': analysis, 'observation': self.get_observation(), 'form': form}, status=400)
        decision = form.cleaned_data['decision']
        if decision == 'revise' and int(analysis.resume_state.get('revisions', 0)) >= 1:
            form.add_error('decision', 'Only one revision can be requested.')
            return render(request, 'observations/intelligence_analysis_detail.html', {'analysis': analysis, 'observation': self.get_observation(), 'form': form}, status=400)
        resume_intelligence_analysis_task.delay(str(analysis.workflow_id), decision)
        messages.success(request, 'Intelligence review action has been requested.')
        return HttpResponseRedirect(reverse('observations:intelligence-detail', kwargs={'pk': analysis.observation_id, 'workflow_id': analysis.workflow_id}))


class ExpertReviewImageMixin(AssignedExpertReviewMixin):
    http_method_names = ['get', 'head', 'options']

    def get_image(self):
        observation = self.get_review_observation()
        if observation is None:
            return None
        return ObservationImage.objects.filter(
            pk=self.kwargs['image_pk'], observation=observation,
        ).first()


class ExpertReviewImageOriginalView(ExpertReviewImageMixin, View):
    """Stream an assigned expert's currently authorized original evidence."""

    def get(self, request, *args, **kwargs):
        image = self.get_image()
        if image is None:
            raise Http404('Image not found.')
        extension = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}.get(image.content_type)
        if extension is None:
            raise Http404('Image not found.')
        try:
            stored_file = private_media_storage().open(image.original_key)
        except (FileNotFoundError, ImproperlyConfigured, OSError, PrivateMediaKeyError):
            raise Http404('Image not found.')
        response = FileResponse(
            stored_file, as_attachment=True,
            filename=f'observation-{image.observation_id}-image-{image.pk}.{extension}',
            content_type=image.content_type,
        )
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    head = get


class ExpertReviewImageDerivativeView(ExpertReviewImageMixin, View):
    """Stream a READY sanitized derivative to its currently assigned expert."""

    def get(self, request, *args, **kwargs):
        image = self.get_image()
        if image is None or image.processing_status != ObservationImage.ProcessingStatus.READY:
            raise Http404('Image preview not found.')
        key = {'optimized': image.optimized_key, 'thumbnail': image.thumbnail_key}.get(self.kwargs['variant'])
        if not key:
            raise Http404('Image preview not found.')
        try:
            stored_file = private_media_storage().open(key)
        except (FileNotFoundError, ImproperlyConfigured, OSError, PrivateMediaKeyError):
            raise Http404('Image preview not found.')
        response = FileResponse(stored_file, content_type=image.content_type)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    head = get


class MyObservationDetailView(LoginRequiredMixin, DetailView):
    template_name = 'observations/my_observation_detail.html'
    context_object_name = 'observation'

    def get_queryset(self):
        return (
            Observation.objects.filter(owner=self.request.user)
            .select_related('category')
            .prefetch_related('tags', 'images')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        images = list(self.object.images.all())
        image_count = len(images)
        context['can_edit'] = self.object.status in {Observation.Status.DRAFT, Observation.Status.NEEDS_INFO}
        context['can_submit'] = self.object.status in {
            Observation.Status.DRAFT,
            Observation.Status.NEEDS_INFO,
        }
        context['can_upload_image'] = context['can_edit'] and image_count < 5
        context['can_archive'] = self.object.status in {
            Observation.Status.VERIFIED,
            Observation.Status.REJECTED,
        }
        context['images'] = images
        context['image_count'] = image_count
        context['remaining_image_slots'] = max(0, 5 - image_count)
        context['has_processing_images'] = any(
            image.processing_status in {
                ObservationImage.ProcessingStatus.PENDING,
                ObservationImage.ProcessingStatus.PROCESSING,
            }
            for image in images
        )
        context['latest_correction_review'] = (
            self.object.verification_reviews.filter(
                decision=VerificationReview.Decision.NEEDS_INFO,
            ).order_by('-created_at', '-pk').first()
        )
        return context


class ObservationArchiveView(LoginRequiredMixin, View):
    """Read-only archive confirmation with an owner/moderator POST transition."""

    http_method_names = ['get', 'head', 'post', 'options']
    template_name = 'observations/observation_confirm_archive.html'

    def get_object(self):
        observation = Observation.objects.filter(pk=self.kwargs['pk']).select_related('category').first()
        if (
            observation is None
            or observation.status not in {Observation.Status.VERIFIED, Observation.Status.REJECTED}
            or not can_archive_observation(observation=observation, actor=self.request.user)
        ):
            raise Http404('This observation is not available for archiving.')
        return observation

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, {'observation': self.get_object()})

    head = get

    def post(self, request, *args, **kwargs):
        try:
            observation = archive_observation(observation_id=self.kwargs['pk'], actor=request.user)
        except ObservationArchiveInvalid:
            raise Http404('This observation is no longer available for archiving.')
        except (ObservationArchiveNotAllowed, ObservationArchiveError):
            raise Http404('This observation is not available for archiving.')
        messages.success(request, 'Your observation has been archived.')
        if observation.owner_id == request.user.pk:
            return HttpResponseRedirect(reverse('observations:detail', kwargs={'pk': observation.pk}))
        return HttpResponseRedirect(reverse('observations:public-list'))


class ObservationImageUploadView(LoginRequiredMixin, FormView):
    form_class = ObservationImageUploadForm
    template_name = 'observations/observation_image_upload.html'

    def get_object(self):
        return Observation.objects.filter(
            pk=self.kwargs['pk'],
            owner=self.request.user,
            status=Observation.Status.DRAFT,
        ).first()

    def dispatch(self, request, *args, **kwargs):
        # LoginRequiredMixin cannot protect an owner-scoped query performed
        # before super().dispatch(), so reject anonymous requests first.
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.observation = self.get_object()
        if self.observation is None:
            raise Http404('This observation is not available for image uploads.')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        image_count = ObservationImage.objects.filter(observation=self.observation).count()
        context.update(
            {
                'observation': self.observation,
                'image_count': image_count,
                'remaining_slots': max(0, 5 - image_count),
            }
        )
        return context

    def form_valid(self, form):
        try:
            image = create_observation_image(
                observation_id=self.observation.pk,
                owner=self.request.user,
                uploaded_file=form.cleaned_data['image'],
                validated_image=form.validated_image,
            )
        except ObservationImageUploadNotAllowed:
            raise Http404('This observation is no longer available for image uploads.')
        except ObservationImageLimitReached:
            form.add_error('image', 'This observation already has the maximum of five images.')
            return self.form_invalid(form)
        except ObservationImageStorageFailure:
            form.add_error(None, 'We could not save this image. Please try again.')
            return self.form_invalid(form)

        messages.success(self.request, f'Image uploaded. Processing status: {image.get_processing_status_display()}.')
        dispatch_image_processing_on_commit(image.pk)
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:detail', kwargs={'pk': self.observation.pk})


class ObservationImageOriginalView(LoginRequiredMixin, View):
    """Stream one private original only to its observation owner."""

    http_method_names = ['get', 'head', 'options']

    def get_object(self):
        return ObservationImage.objects.select_related('observation').filter(
            pk=self.kwargs['image_pk'],
            observation__pk=self.kwargs['pk'],
            observation__owner=self.request.user,
        ).first()

    def get(self, request, *args, **kwargs):
        image = self.get_object()
        if image is None:
            raise Http404('Image not found.')

        extension = {
            'image/jpeg': 'jpg',
            'image/png': 'png',
            'image/webp': 'webp',
        }.get(image.content_type)
        if extension is None:
            raise Http404('Image not found.')

        try:
            stored_file = private_media_storage().open(image.original_key)
        except (FileNotFoundError, ImproperlyConfigured, OSError, PrivateMediaKeyError):
            # Missing/failed private storage is not a reason to reveal its key
            # or filesystem/object-store details, and retrieval never mutates it.
            raise Http404('Image not found.')

        response = FileResponse(
            stored_file,
            as_attachment=True,
            filename=f'observation-{image.observation_id}-image-{image.pk}.{extension}',
            content_type=image.content_type,
        )
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    head = get


class ObservationImageDerivativeView(LoginRequiredMixin, View):
    """Stream a READY derivative only to its observation owner."""

    http_method_names = ['get', 'head', 'options']

    def get_object(self):
        return ObservationImage.objects.select_related('observation').filter(
            pk=self.kwargs['image_pk'],
            observation__pk=self.kwargs['pk'],
            observation__owner=self.request.user,
            processing_status=ObservationImage.ProcessingStatus.READY,
        ).first()

    def get(self, request, *args, **kwargs):
        image = self.get_object()
        if image is None:
            raise Http404('Image preview not found.')
        key = {
            'optimized': image.optimized_key,
            'thumbnail': image.thumbnail_key,
        }.get(self.kwargs['variant'])
        if not key:
            raise Http404('Image preview not found.')
        try:
            stored_file = private_media_storage().open(key)
        except (FileNotFoundError, ImproperlyConfigured, OSError, PrivateMediaKeyError):
            raise Http404('Image preview not found.')
        response = FileResponse(stored_file, content_type=image.content_type)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    head = get


class ObservationImageDeleteView(LoginRequiredMixin, View):
    """Owner-only Draft confirmation and deletion through the media service."""

    http_method_names = ['get', 'head', 'post', 'options']
    template_name = 'observations/observation_image_confirm_delete.html'

    def get_object(self):
        return ObservationImage.objects.select_related('observation').filter(
            pk=self.kwargs['image_pk'],
            observation__pk=self.kwargs['pk'],
            observation__owner=self.request.user,
            observation__status=Observation.Status.DRAFT,
        ).first()

    def get(self, request, *args, **kwargs):
        image = self.get_object()
        if image is None:
            raise Http404('Image not found.')
        return render(request, self.template_name, {'observation': image.observation, 'image': image})

    head = get

    def post(self, request, *args, **kwargs):
        try:
            delete_observation_image(
                observation_id=self.kwargs['pk'],
                image_id=self.kwargs['image_pk'],
                owner=request.user,
            )
        except ObservationImageDeletionNotAllowed:
            raise Http404('Image not found.')
        messages.success(
            request,
            'Image removed. Private storage cleanup has been scheduled.',
        )
        return HttpResponseRedirect(
            reverse('observations:detail', kwargs={'pk': self.kwargs['pk']})
        )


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
        if observation.status not in {Observation.Status.DRAFT, Observation.Status.NEEDS_INFO}:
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
                    status__in=(Observation.Status.DRAFT, Observation.Status.NEEDS_INFO),
                ).first()
                if locked_observation is None:
                    raise Http404('This observation is no longer available for editing.')

                changed = Observation.objects.filter(
                    pk=locked_observation.pk,
                    owner=self.request.user,
                    status__in=(Observation.Status.DRAFT, Observation.Status.NEEDS_INFO),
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

        messages.success(self.request, 'Your observation has been updated.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:detail', kwargs={'pk': self.object.pk})


class ObservationSubmitView(LoginRequiredMixin, FormView):
    """Owner confirmation page for the server-controlled submission transition."""

    form_class = ObservationSubmissionForm
    template_name = 'observations/observation_confirm_submit.html'

    def get_observation(self):
        return Observation.objects.filter(
            pk=self.kwargs['pk'],
            owner=self.request.user,
            status__in=(Observation.Status.DRAFT, Observation.Status.NEEDS_INFO),
        ).first()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.observation = self.get_observation()
        if self.observation is None:
            raise Http404('This observation is not available for submission.')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['observation'] = self.observation
        return context

    def form_valid(self, form):
        try:
            self.object = submit_observation(
                observation_id=self.observation.pk,
                actor=self.request.user,
            )
        except ObservationSubmissionError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, 'Your observation has been submitted for review.')
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse('observations:detail', kwargs={'pk': self.object.pk})


class ObservationReviewClaimView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """POST-only expert claim endpoint; review details arrive in a later task."""

    permission_required = (
        'observations.access_review_queue',
        'observations.claim_observation_review',
    )
    http_method_names = ['post', 'options']

    def post(self, request, *args, **kwargs):
        try:
            claim_observation_review(
                observation_id=self.kwargs['pk'],
                actor=request.user,
            )
        except ObservationClaimNotAllowed:
            raise Http404('This observation is not available for claim.')
        except ObservationClaimInvalid:
            messages.error(request, 'This observation is no longer available for claim.')
            return HttpResponseRedirect(reverse('observations:review-queue'))
        except ObservationClaimError:
            raise Http404('This observation is not available for claim.')

        messages.success(request, 'Observation claimed and added to your review workspace.')
        return HttpResponseRedirect(reverse('observations:review-workspace'))


class ObservationReviewDecisionView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    permission_required = ('observations.access_review_queue', 'observations.decide_observation_verification')
    form_class = ObservationDecisionForm
    template_name = 'observations/observation_review_decision.html'

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.observation = Observation.objects.filter(
            pk=kwargs['pk'], assigned_expert=request.user, status=Observation.Status.UNDER_REVIEW,
        ).first()
        if self.observation is None:
            raise Http404('This observation is not available for review.')
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['observation'] = self.observation
        return kwargs

    def form_valid(self, form):
        try:
            decide_observation_review(observation_id=self.observation.pk, actor=self.request.user,
                                       decision=form.cleaned_data['decision'], rationale=form.cleaned_data['rationale'])
        except ObservationDecisionError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, 'Verification decision recorded.')
        return HttpResponseRedirect(reverse('observations:review-workspace'))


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
        except PrivateMediaKeyError:
            # The cascading media signal rolls the deletion transaction back.
            # Do not expose malformed private-object metadata to the owner.
            form.add_error(None, 'This draft cannot be deleted because its media records need attention.')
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


def public_observation_detail_context(request, observation):
    """Build public-detail context without exposing the raw observation model."""
    from apps.engagement.forms import CommentForm
    from apps.engagement.services import visible_comments_for_observation

    comments_page = Paginator(visible_comments_for_observation(observation), 10).get_page(
        request.GET.get('page'),
    )
    return {
        'public_observation': public_presentation(observation),
        'comments': comments_page,
        'comment_form': CommentForm() if request.user.is_authenticated else None,
        'comment_create_url': reverse('engagement:comment-create', kwargs={'observation_pk': observation.pk}),
        'content_report_url': reverse('engagement:content-report-create', kwargs={'observation_pk': observation.pk}),
    }


class PublicObservationDetailView(DetailView):
    template_name = 'observations/public_observation_detail.html'
    context_object_name = 'observation'

    def get_queryset(self):
        return public_observations().select_related('category').prefetch_related('tags')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Public templates receive only the allowlisted presentation mapping.
        context.pop('observation', None)
        context.update(public_observation_detail_context(self.request, self.object))
        return context
