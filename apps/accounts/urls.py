from django.contrib.auth import views as auth_views
from django.urls import path

from .forms import EcoTraceAuthenticationForm
from .views import (
    DashboardView,
    EcoTraceLoginView,
    ProfileDetailView,
    ProfileUpdateView,
    RegistrationView,
)


app_name = 'accounts'

urlpatterns = [
    path('register/', RegistrationView.as_view(), name='register'),
    path(
        'login/',
        EcoTraceLoginView.as_view(
            authentication_form=EcoTraceAuthenticationForm,
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('profile/', ProfileDetailView.as_view(), name='profile'),
    path('profile/edit/', ProfileUpdateView.as_view(), name='profile-edit'),
]
