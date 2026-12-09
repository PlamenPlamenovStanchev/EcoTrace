from django.urls import path

from .views import (
    ApiRootView,
    PublicObservationDetailApiView,
    PublicObservationListApiView,
    PublicObservationMapApiView,
    PublicStatisticsApiView,
    MyStatisticsApiView,
)


app_name = 'api'

urlpatterns = [
    path('', ApiRootView.as_view(), name='root'),
    path('statistics/', PublicStatisticsApiView.as_view(), name='public-statistics'),
    path('me/statistics/', MyStatisticsApiView.as_view(), name='my-statistics'),
    path('map/observations/', PublicObservationMapApiView.as_view(), name='map-observation-list'),
    path('observations/', PublicObservationListApiView.as_view(), name='observation-list'),
    path(
        'observations/<int:pk>/',
        PublicObservationDetailApiView.as_view(),
        name='observation-detail',
    ),
]
