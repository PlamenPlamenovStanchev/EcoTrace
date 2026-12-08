from django.urls import path

from .views import (
    CollectionCreateView,
    CollectionDeleteView,
    CollectionDetailView,
    CollectionListView,
    CollectionUpdateView,
    CommentCreateView,
    CommentDeleteView,
    CommentUpdateView,
    ContentReportCreateView,
    ModeratorReportDetailView,
    ModeratorReportQueueView,
)


app_name = 'engagement'

urlpatterns = [
    path('collections/', CollectionListView.as_view(), name='collection-list'),
    path('collections/create/', CollectionCreateView.as_view(), name='collection-create'),
    path('collections/<int:pk>/', CollectionDetailView.as_view(), name='collection-detail'),
    path('collections/<int:pk>/edit/', CollectionUpdateView.as_view(), name='collection-update'),
    path('collections/<int:pk>/delete/', CollectionDeleteView.as_view(), name='collection-delete'),
    path('observations/<int:observation_pk>/comments/create/', CommentCreateView.as_view(), name='comment-create'),
    path('observations/<int:observation_pk>/report/', ContentReportCreateView.as_view(), name='content-report-create'),
    path('moderation/reports/', ModeratorReportQueueView.as_view(), name='moderator-report-queue'),
    path('moderation/reports/<int:pk>/', ModeratorReportDetailView.as_view(), name='moderator-report-detail'),
    path('comments/<int:pk>/edit/', CommentUpdateView.as_view(), name='comment-update'),
    path('comments/<int:pk>/delete/', CommentDeleteView.as_view(), name='comment-delete'),
]
