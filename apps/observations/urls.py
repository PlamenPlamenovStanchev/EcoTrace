from django.urls import path

from .views import (
    MyObservationDetailView,
    MyObservationListView,
    ObservationCreateView,
    ObservationDeleteView,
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
    path('<int:pk>/', PublicObservationDetailView.as_view(), name='public-detail'),
]
