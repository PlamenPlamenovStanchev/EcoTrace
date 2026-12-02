import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.urls import reverse

from apps.accounts.forms import RegistrationForm

User = get_user_model()


pytestmark = pytest.mark.django_db


def registration_data(**overrides):
    data = {
        'username': 'new-observer',
        'email': 'Observer@Example.COM',
        'password1': 'A-strong-password-2026',
        'password2': 'A-strong-password-2026',
    }
    data.update(overrides)
    return data


def test_registration_page_is_accessible(client):
    response = client.get(reverse('accounts:register'))

    assert response.status_code == 200
    assert 'csrfmiddlewaretoken' in response.content.decode()
    assert 'accounts/register.html' in [template.name for template in response.templates]


def test_registration_form_uses_the_custom_user_model():
    assert RegistrationForm._meta.model is User


def test_registration_creates_normal_user_with_hashed_password_and_prg(client):
    response = client.post(reverse('accounts:register'), registration_data())

    assert response.status_code == 302
    assert response.url == reverse('accounts:login')
    user = User.objects.get(username='new-observer')
    assert user.email == 'observer@example.com'
    assert user.check_password('A-strong-password-2026')
    assert user.password != 'A-strong-password-2026'
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.groups.count() == 0

    login_response = client.get(response.url)
    assert login_response.status_code == 200
    assert 'registration/login.html' in [template.name for template in login_response.templates]


def test_registration_rejects_password_confirmation_mismatch(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(password2='different-password-2026'),
    )

    assert response.status_code == 200
    assert User.objects.filter(username='new-observer').exists() is False
    assert 'password2' in response.context['form'].errors


def test_registration_rejects_weak_password(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(password1='password', password2='password'),
    )

    assert response.status_code == 200
    assert 'password2' in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


def test_registration_rejects_duplicate_username(client):
    User.objects.create_user('new-observer', 'existing@example.com', 'password')

    response = client.post(reverse('accounts:register'), registration_data())

    assert response.status_code == 200
    assert 'username' in response.context['form'].errors


def test_registration_rejects_case_insensitive_duplicate_email(client):
    User.objects.create_user('existing-observer', 'observer@example.com', 'password')

    response = client.post(reverse('accounts:register'), registration_data())

    assert response.status_code == 200
    assert 'email' in response.context['form'].errors


def test_registration_handles_a_concurrent_database_duplicate_safely(client, monkeypatch):
    def raise_integrity_error(*args, **kwargs):
        raise IntegrityError

    monkeypatch.setattr(User, 'save', raise_integrity_error)

    response = client.post(reverse('accounts:register'), registration_data())

    assert response.status_code == 200
    assert response.context['form'].non_field_errors()
    assert User.objects.filter(username='new-observer').exists() is False


@pytest.mark.parametrize('field', ['username', 'email', 'password1', 'password2'])
def test_registration_rejects_missing_required_values(client, field):
    data = registration_data()
    data.pop(field)
    response = client.post(reverse('accounts:register'), data)

    assert response.status_code == 200
    assert field in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


@pytest.mark.parametrize('field', ['password1', 'password2'])
def test_registration_rejects_empty_password_values(client, field):
    response = client.post(reverse('accounts:register'), registration_data(**{field: ''}))

    assert response.status_code == 200
    assert field in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


def test_registration_rejects_whitespace_only_password1(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(password1='   '),
    )

    assert response.status_code == 200
    assert 'password1' in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


def test_registration_rejects_whitespace_only_password2(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(password2='   '),
    )

    assert response.status_code == 200
    assert 'password2' in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


def test_registration_rejects_matching_whitespace_only_passwords(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(password1='   ', password2='   '),
    )

    assert response.status_code == 200
    assert 'password1' in response.context['form'].errors
    assert 'password2' in response.context['form'].errors
    assert User.objects.filter(username='new-observer').exists() is False


def test_registration_preserves_valid_password_spaces_for_authentication(client):
    password = ' leading and internal spaces 2026! '
    response = client.post(
        reverse('accounts:register'),
        registration_data(password1=password, password2=password),
    )

    assert response.status_code == 302
    user = User.objects.get(username='new-observer')
    assert user.check_password(password)
    assert user.check_password(password.strip()) is False

    login_response = client.post(
        reverse('accounts:login'),
        {'username': user.username, 'password': password},
    )
    assert login_response.status_code == 302
    assert login_response.url == reverse('accounts:dashboard')


def test_registration_ignores_privileged_posted_fields(client):
    response = client.post(
        reverse('accounts:register'),
        registration_data(
            is_staff='1',
            is_superuser='1',
            groups='1',
            user_permissions='1',
        ),
    )

    assert response.status_code == 302
    user = User.objects.get(username='new-observer')
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.groups.count() == 0
    assert user.user_permissions.count() == 0


def test_authenticated_user_cannot_access_registration(client, owner):
    client.force_login(owner)

    response = client.get(reverse('accounts:register'))

    assert response.status_code == 302
    assert response.url == reverse('accounts:dashboard')


def test_login_uses_a_generic_invalid_credentials_error(client, owner):
    unknown_response = client.post(
        reverse('accounts:login'),
        {'username': 'unknown-user', 'password': 'wrong-password'},
    )
    known_response = client.post(
        reverse('accounts:login'),
        {'username': owner.username, 'password': 'wrong-password'},
    )

    assert unknown_response.status_code == 200
    assert known_response.status_code == 200
    assert unknown_response.context['form'].non_field_errors() == known_response.context['form'].non_field_errors()
