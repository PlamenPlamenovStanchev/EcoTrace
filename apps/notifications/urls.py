from django.urls import path

from .views import NotificationInboxView, NotificationMarkAllReadView, NotificationMarkReadView


app_name = 'notifications'

urlpatterns = [
    path('notifications/', NotificationInboxView.as_view(), name='inbox'),
    path('notifications/<int:pk>/read/', NotificationMarkReadView.as_view(), name='mark-read'),
    path('notifications/read-all/', NotificationMarkAllReadView.as_view(), name='mark-all-read'),
]
