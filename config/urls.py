"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.conf import settings
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/v1/', include(('apps.api.urls', 'api'), namespace='v1')),
    path('', include('apps.core.urls')),
    path('accounts/', include('apps.accounts.urls')),
    path('observations/', include('apps.observations.urls')),
    path('', include('apps.notifications.urls')),
    path('', include('apps.engagement.urls')),
]

if settings.GOOGLE_OAUTH_ENABLED:
    from allauth.socialaccount import views as socialaccount_views

    urlpatterns.append(
        path('accounts/', include('allauth.socialaccount.providers.google.urls')),
    )
    urlpatterns.append(
        path(
            'accounts/google/login/cancelled/',
            socialaccount_views.login_cancelled,
            name='socialaccount_login_cancelled',
        ),
    )
