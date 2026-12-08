from django.http import Http404, HttpResponseRedirect
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import ListView

from apps.observations.models import Observation

from .models import Notification


class NotificationInboxView(LoginRequiredMixin, ListView):
    template_name = 'notifications/inbox.html'
    context_object_name = 'notifications'
    paginate_by = 10

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).order_by('-created_at', '-pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        identifiers = {
            item.target_identifier for item in context['notifications']
            if item.target_identifier.isdigit()
        }
        accessible_ids = set(
            Observation.objects.filter(owner=self.request.user, pk__in=identifiers).values_list('pk', flat=True)
        )
        for item in context['notifications']:
            item.target_url = (
                reverse('observations:detail', kwargs={'pk': item.target_identifier})
                if item.target_identifier.isdigit() and int(item.target_identifier) in accessible_ids
                else None
            )
        return context


class NotificationMutationView(LoginRequiredMixin, View):
    http_method_names = ['post', 'options']

    def inbox_redirect(self):
        return HttpResponseRedirect(reverse('notifications:inbox'))


class NotificationMarkReadView(NotificationMutationView):
    def post(self, request, *args, **kwargs):
        notification = Notification.objects.filter(pk=kwargs['pk'], recipient=request.user).first()
        if notification is None:
            raise Http404('Notification not found.')
        Notification.objects.filter(pk=notification.pk, read_at__isnull=True).update(read_at=timezone.now())
        return self.inbox_redirect()


class NotificationMarkAllReadView(NotificationMutationView):
    def post(self, request, *args, **kwargs):
        Notification.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return self.inbox_redirect()
