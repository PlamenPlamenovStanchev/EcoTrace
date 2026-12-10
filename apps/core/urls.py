from django.urls import path

from .views import AboutView, HomeView, PublicMapView, PublicStatisticsView


app_name = 'core'

urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('about/', AboutView.as_view(), name='about'),
    path('map/', PublicMapView.as_view(), name='public-map'),
    path('statistics/', PublicStatisticsView.as_view(), name='public-statistics'),
]
