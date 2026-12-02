import pytest
from django.template.loader import get_template
from django.test import Client, override_settings


pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ('path', 'status_code', 'template_name', 'expected_text'),
    [
        ('/_test-errors/forbidden/', 403, '403.html', 'Access denied'),
        ('/_test-errors/not-found/', 404, '404.html', 'Page not found'),
        ('/_test-errors/server-error/', 500, '500.html', 'Something went wrong'),
    ],
)
@override_settings(DEBUG=False, ROOT_URLCONF='tests.error_urls')
def test_custom_error_templates_render_for_real_error_responses(
    path,
    status_code,
    template_name,
    expected_text,
):
    client = Client(raise_request_exception=False)

    response = client.get(path)
    content = response.content.decode()

    assert response.status_code == status_code
    assert template_name in [template.name for template in response.templates]
    assert expected_text in content
    assert 'test-only internal exception' not in content
    assert 'Traceback' not in content


def test_500_template_renders_without_request_or_user_context():
    content = get_template('500.html').render({})

    assert 'Something went wrong' in content
    assert 'Return home' in content
