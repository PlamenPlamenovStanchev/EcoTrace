from pathlib import Path

import pytest
from django.template.loader import get_template
from django.urls import reverse


pytestmark = pytest.mark.django_db


TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / 'templates'
PROJECT_TEMPLATE_NAMES = tuple(
    path.relative_to(TEMPLATE_ROOT).as_posix()
    for path in sorted(TEMPLATE_ROOT.rglob('*.html'))
)


@pytest.mark.parametrize('template_name', PROJECT_TEMPLATE_NAMES)
def test_every_project_template_compiles(template_name):
    assert get_template(template_name)


@pytest.mark.parametrize('template_name', ['403.html', '404.html', '500.html'])
def test_custom_error_templates_are_available(template_name):
    assert get_template(template_name)


def test_public_pages_use_the_shared_base_and_anonymous_navigation(client):
    response = client.get(reverse('core:home'))
    content = response.content.decode()

    assert response.status_code == 200
    assert 'base.html' in [template.name for template in response.templates]
    assert 'Create account' in content
    assert 'Sign in' in content
    assert 'Dashboard' not in content
    assert 'css/ecotrace.css' in content
    assert 'images/favicon.svg' in content
    assert 'data-react-island' not in content


def test_authenticated_navigation_includes_post_logout_form(client, owner):
    client.force_login(owner)
    response = client.get(reverse('accounts:dashboard'))
    content = response.content.decode()
    logout_url = reverse('accounts:logout')

    assert response.status_code == 200
    assert 'base.html' in [template.name for template in response.templates]
    assert reverse('accounts:profile') in content
    assert f'action="{logout_url}"' in content
    assert 'method="post"' in content
    assert 'csrfmiddlewaretoken' in content


@pytest.mark.parametrize(
    'route_name',
    [
        'accounts:register', 'accounts:login', 'accounts:profile', 'accounts:profile-edit',
        'observations:create', 'observations:my-list',
    ],
)
def test_account_pages_use_shared_base(client, owner, route_name):
    if route_name.startswith('accounts:profile') or route_name.startswith('observations:'):
        client.force_login(owner)

    response = client.get(reverse(route_name))

    assert response.status_code == 200
    assert 'base.html' in [template.name for template in response.templates]


def test_registration_and_login_render_validation_errors(client):
    registration_response = client.post(
        reverse('accounts:register'),
        {
            'username': 'invalid-registration',
            'email': 'invalid@example.com',
            'password1': 'A-strong-password-2026',
            'password2': 'different-password-2026',
        },
    )
    login_response = client.post(
        reverse('accounts:login'),
        {'username': 'unknown-user', 'password': 'wrong-password'},
    )

    assert registration_response.status_code == 200
    assert 'password2' in registration_response.context['form'].errors
    assert login_response.status_code == 200
    assert login_response.context['form'].non_field_errors()
