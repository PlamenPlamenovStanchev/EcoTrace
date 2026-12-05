from django.urls import path

from .views import (
    MyObservationDetailView,
    MyObservationListView,
    ObservationCreateView,
    ObservationDeleteView,
    ObservationImageUploadView,
    ObservationImageOriginalView,
    ObservationImageDerivativeView,
    ObservationImageDeleteView,
    ObservationUpdateView,
    PublicObservationDetailView,
    PublicObservationListView,
)


app_name = 'observations'

urlpatterns = [
    path('', PublicObservationListView.as_view(), name='public-list'),
    path('my/', MyObservationListView.as_view(), name='my-list'),
    path('create/', ObservationCreateView.as_view(), name='create'),
    path('my/<int:pk>/', MyObservationDetailView.as_view(), name='detail'),
    path('my/<int:pk>/edit/', ObservationUpdateView.as_view(), name='edit'),
    path('my/<int:pk>/delete/', ObservationDeleteView.as_view(), name='delete'),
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
