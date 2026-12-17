from django.urls import path

from .views import (
    MyObservationDetailView,
    MyObservationListView,
    ExpertReviewQueueView,
    ExpertReviewWorkspaceView,
    ExpertReviewDetailView,
    IntelligenceAnalysisStartView,
    IntelligenceAnalysisDetailView,
    IntelligenceAnalysisDecisionView,
    ExpertReviewImageOriginalView,
    ExpertReviewImageDerivativeView,
    ObservationCreateView,
    ObservationArchiveView,
    ObservationDeleteView,
    ObservationImageUploadView,
    ObservationImageOriginalView,
    ObservationImageDerivativeView,
    ObservationImageDeleteView,
    ObservationReviewClaimView,
    ObservationReviewDecisionView,
    ObservationSubmitView,
    ObservationUpdateView,
    PublicObservationDetailView,
    PublicObservationListView,
)


app_name = 'observations'

urlpatterns = [
    path('', PublicObservationListView.as_view(), name='public-list'),
    path('my/', MyObservationListView.as_view(), name='my-list'),
    path('reviews/', ExpertReviewQueueView.as_view(), name='review-queue'),
    path('reviews/assigned/', ExpertReviewWorkspaceView.as_view(), name='review-workspace'),
    path('reviews/<int:pk>/', ExpertReviewDetailView.as_view(), name='review-detail'),
    path('reviews/<int:pk>/intelligence/start/', IntelligenceAnalysisStartView.as_view(), name='intelligence-start'),
    path('reviews/<int:pk>/intelligence/<uuid:workflow_id>/', IntelligenceAnalysisDetailView.as_view(), name='intelligence-detail'),
    path('reviews/<int:pk>/intelligence/<uuid:workflow_id>/decision/', IntelligenceAnalysisDecisionView.as_view(), name='intelligence-decision'),
    path('reviews/<int:pk>/images/<int:image_pk>/original/', ExpertReviewImageOriginalView.as_view(), name='review-image-original'),
    path('reviews/<int:pk>/images/<int:image_pk>/<str:variant>/', ExpertReviewImageDerivativeView.as_view(), name='review-image-derivative'),
    path('reviews/<int:pk>/claim/', ObservationReviewClaimView.as_view(), name='review-claim'),
    path('reviews/<int:pk>/decision/', ObservationReviewDecisionView.as_view(), name='review-decision'),
    path('create/', ObservationCreateView.as_view(), name='create'),
    path('my/<int:pk>/', MyObservationDetailView.as_view(), name='detail'),
    path('my/<int:pk>/edit/', ObservationUpdateView.as_view(), name='edit'),
    path('my/<int:pk>/submit/', ObservationSubmitView.as_view(), name='submit'),
    path('my/<int:pk>/delete/', ObservationDeleteView.as_view(), name='delete'),
    path('my/<int:pk>/archive/', ObservationArchiveView.as_view(), name='archive'),
    path('my/<int:pk>/images/upload/', ObservationImageUploadView.as_view(), name='image-upload'),
    path(
        'my/<int:pk>/images/<int:image_pk>/original/',
        ObservationImageOriginalView.as_view(),
        name='image-original',
    ),
    path(
        'my/<int:pk>/images/<int:image_pk>/delete/',
        ObservationImageDeleteView.as_view(),
        name='image-delete',
    ),
    path(
        'my/<int:pk>/images/<int:image_pk>/<str:variant>/',
        ObservationImageDerivativeView.as_view(),
        name='image-derivative',
    ),
    path('<int:pk>/', PublicObservationDetailView.as_view(), name='public-detail'),
]
