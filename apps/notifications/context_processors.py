def unread_notification_count(request):
    """Provide navigation with a cheap unread count only for normal signed-in requests."""
    if not getattr(request.user, 'is_authenticated', False) or request.resolver_match is None:
        return {}

    from .models import Notification

    return {
        'unread_notification_count': Notification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).count(),
    }
