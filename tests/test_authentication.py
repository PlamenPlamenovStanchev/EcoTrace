import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse


User = get_user_model()
pytestmark = pytest.mark.django_db


def test_public_home_and_about_pages_are_accessible(client):
    assert client.get(reverse('core:home')).status_code == 200
    assert client.get(reverse('core:about')).status_code == 200


def test_successful_login_creates_a_session_and_redirects_to_dashboard(client, owner):
    response = client.post(
        reverse('accounts:login'),
        {'username': owner.username, 'password': 'correct-horse-battery-staple'},
    )
    assert response.status_code == 302
    assert response.url == reverse('accounts:dashboard')
    assert client.session.get('_auth_user_id') == str(owner.pk)


def test_inactive_user_cannot_log_in(client):
    user = User.objects.create_user('inactive', 'inactive@example.com', 'correct-horse-battery-staple')
    user.is_active = False
    user.save(update_fields={'is_active'})
    response = client.post(
        reverse('accounts:login'),
        {'username': user.username, 'password': 'correct-horse-battery-staple'},
    )
    assert response.status_code == 200
    assert response.context['form'].non_field_errors()
    assert '_auth_user_id' not in client.session


def test_dashboard_requires_login_with_a_safe_next_parameter(client):
    response = client.get(reverse('accounts:dashboard'))
    assert response.status_code == 302
    assert response.url == f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}"


def test_authenticated_user_can_access_dashboard(client, owner):
    client.force_login(owner)
    response = client.get(reverse('accounts:dashboard'))
    assert response.status_code == 200
    assert response.context['user'] == owner


def test_login_honours_a_safe_next_destination(client, owner):
    response = client.post(
        f"{reverse('accounts:login')}?next={reverse('core:about')}",
        {'username': owner.username, 'password': 'correct-horse-battery-staple', 'next': reverse('core:about')},
    )
    assert response.status_code == 302
    assert response.url == reverse('core:about')


@pytest.mark.parametrize('unsafe_next', ['https://attacker.example/redirect', '//attacker.example/redirect'])
def test_login_rejects_unsafe_next_destinations(client, owner, unsafe_next):
    response = client.post(
        reverse('accounts:login'),
        {
            'username': owner.username,
            'password': 'correct-horse-battery-staple',
            'next': unsafe_next,
        },
    )
    assert response.status_code == 302
    assert response.url == reverse('accounts:dashboard')


def test_login_template_preserves_next_parameter(client):
    dashboard_url = reverse('accounts:dashboard')
    response = client.get(f"{reverse('accounts:login')}?next={dashboard_url}")
    assert response.status_code == 200
    assert f'name="next" value="{dashboard_url}"' in response.content.decode()


def test_logout_requires_post_and_get_preserves_session(client, owner):
    client.force_login(owner)
    get_response = client.get(reverse('accounts:logout'))
    assert get_response.status_code == 405
    assert client.session.get('_auth_user_id') == str(owner.pk)
    post_response = client.post(reverse('accounts:logout'))
    assert post_response.status_code == 302
    assert post_response.url == reverse('core:home')
    assert '_auth_user_id' not in client.session


def test_login_and_logout_reject_missing_csrf_tokens(owner):
    csrf_client = Client(enforce_csrf_checks=True)
    login_response = csrf_client.post(
        reverse('accounts:login'),
        {'username': owner.username, 'password': 'correct-horse-battery-staple'},
    )
    assert login_response.status_code == 403
    csrf_client.force_login(owner)
    logout_response = csrf_client.post(reverse('accounts:logout'))
    assert logout_response.status_code == 403
    assert csrf_client.session.get('_auth_user_id') == str(owner.pk)


def test_registration_and_profile_update_reject_missing_csrf_tokens(owner):
    csrf_client = Client(enforce_csrf_checks=True)
    registration_response = csrf_client.post(
        reverse('accounts:register'),
        {
            'username': 'csrf-user',
            'email': 'csrf@example.com',
            'password1': 'A-strong-password-2026',
            'password2': 'A-strong-password-2026',
        },
    )
    assert registration_response.status_code == 403
    assert User.objects.filter(username='csrf-user').exists() is False

    csrf_client.force_login(owner)
    profile_response = csrf_client.post(
        reverse('accounts:profile-edit'),
        {'display_name': 'Tampered by CSRF', 'bio': 'Should not persist.'},
    )
    assert profile_response.status_code == 403
    owner.refresh_from_db()
    assert owner.display_name == ''
    assert owner.bio == ''
