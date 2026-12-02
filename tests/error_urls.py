from django.core.exceptions import PermissionDenied
from django.urls import include, path


def forbidden_view(request):
    raise PermissionDenied


def server_error_view(request):
    raise RuntimeError('test-only internal exception')


urlpatterns = [
    path('', include('config.urls')),
    path('_test-errors/forbidden/', forbidden_view),
    path('_test-errors/server-error/', server_error_view),
]
