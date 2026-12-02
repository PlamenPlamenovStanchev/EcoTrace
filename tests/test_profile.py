import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.forms import ProfileForm


User = get_user_model()
pytestmark = pytest.mark.django_db


def test_anonymous_profile_routes_redirect_to_login(client):
    detail_response = client.get(reverse('accounts:profile'))
    edit_response = client.get(reverse('accounts:profile-edit'))

    assert detail_response.status_code == 302
    assert edit_response.status_code == 302
    assert detail_response.url == f"{reverse('accounts:login')}?next={reverse('accounts:profile')}"
    assert edit_response.url == f"{reverse('accounts:login')}?next={reverse('accounts:profile-edit')}"


def test_profile_detail_always_selects_the_authenticated_user(client, owner):
    other_user = User.objects.create_user('other', 'other@example.com', 'password')
    client.force_login(owner)

    response = client.get(reverse('accounts:profile'))

    assert response.status_code == 200
    assert response.context['profile_user'] == owner
    assert other_user.username not in response.content.decode()


def test_profile_update_changes_only_allowed_fields_and_uses_prg(client, owner):
    client.force_login(owner)
    response = client.post(
        reverse('accounts:profile-edit'),
        {
            'display_name': 'Eco Observer',
            'bio': 'I document nearby habitats.',
            'email': 'attacker@example.com',
        },
    )

    assert response.status_code == 302
    assert response.url == reverse('accounts:profile')
    owner.refresh_from_db()
    assert owner.display_name == 'Eco Observer'
    assert owner.bio == 'I document nearby habitats.'
    assert owner.email == 'owner@example.com'


@pytest.mark.parametrize(
    ('field', 'value'),
    [('display_name', 'x' * 101), ('bio', 'x' * 501)],
)
def test_profile_update_rejects_model_field_length_violations(client, owner, field, value):
    client.force_login(owner)
    response = client.post(
        reverse('accounts:profile-edit'),
        {field: value},
    )

    assert response.status_code == 200
    assert field in response.context['form'].errors
    owner.refresh_from_db()
    assert owner.display_name == ''
    assert owner.bio == ''


def test_email_field_is_server_side_disabled_and_tamper_proof(client, owner):
    client.force_login(owner)
    response = client.get(reverse('accounts:profile-edit'))

    assert response.status_code == 200
    assert response.context['form'].fields['email'].disabled is True
    assert response.context['form'].fields['email'].initial == owner.email
    assert 'disabled' in response.content.decode()

    client.post(
        reverse('accounts:profile-edit'),
        {'display_name': 'Updated', 'bio': '', 'email': 'attacker@example.com'},
    )
    owner.refresh_from_db()
    assert owner.email == 'owner@example.com'


def test_profile_form_allowlists_only_profile_fields():
    assert ProfileForm._meta.fields == ('display_name', 'bio')


def test_privileged_posted_fields_cannot_modify_the_current_user(client, owner):
    client.force_login(owner)
    response = client.post(
        reverse('accounts:profile-edit'),
        {
            'display_name': 'Updated',
            'bio': 'Safe profile text.',
            'is_staff': '1',
            'is_superuser': '1',
            'is_active': '0',
            'groups': '1',
            'user_permissions': '1',
        },
    )

    assert response.status_code == 302
    owner.refresh_from_db()
    assert owner.is_staff is False
    assert owner.is_superuser is False
    assert owner.is_active is True
    assert owner.groups.count() == 0
    assert owner.user_permissions.count() == 0


def test_profile_update_cannot_modify_another_user(client, owner):
    other_user = User.objects.create_user('other', 'other@example.com', 'password')
    client.force_login(owner)
    client.post(
        reverse('accounts:profile-edit'),
        {'display_name': 'Owner only', 'bio': 'Updated by owner.'},
    )

    owner.refresh_from_db()
    other_user.refresh_from_db()
    assert owner.display_name == 'Owner only'
    assert other_user.display_name == ''
    assert other_user.bio == ''


def test_profile_update_preserves_concurrent_identity_and_admin_changes(client, owner, monkeypatch):
    original_save = ProfileForm.save

    def save_after_concurrent_change(form, commit=True):
        User.objects.filter(pk=form.instance.pk).update(
            email='concurrent@example.com',
            is_staff=True,
        )
        return original_save(form, commit=commit)

    monkeypatch.setattr(ProfileForm, 'save', save_after_concurrent_change)
    client.force_login(owner)

    response = client.post(
        reverse('accounts:profile-edit'),
        {'display_name': 'Updated safely', 'bio': 'Profile-only update.'},
    )

    assert response.status_code == 302
    owner.refresh_from_db()
    assert owner.display_name == 'Updated safely'
    assert owner.bio == 'Profile-only update.'
    assert owner.email == 'concurrent@example.com'
    assert owner.is_staff is True


def test_profile_biography_is_html_escaped(client, owner):
    owner.bio = '<script>alert("unsafe")</script>'
    owner.save(update_fields={'bio'})
    client.force_login(owner)

    response = client.get(reverse('accounts:profile'))
    content = response.content.decode()

    assert '<script>' not in content
    assert '&lt;script&gt;' in content
