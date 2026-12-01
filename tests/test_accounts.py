import pytest
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.admin import UserAdmin
from apps.accounts.models import User


pytestmark = pytest.mark.django_db


def test_custom_user_model_is_registered():
    assert admin.site._registry[User].__class__ is UserAdmin


def test_create_user_normalizes_email():
    user = User.objects.create_user('normal', '  Normal@Example.COM  ', 'password')

    assert user.email == 'normal@example.com'
    assert user.check_password('password')


def test_create_superuser_sets_standard_privileges():
    user = User.objects.create_superuser('root', 'root@example.com', 'password')

    assert user.is_staff is True
    assert user.is_superuser is True
    assert user.is_active is True


@pytest.mark.parametrize('email', [None, '', '   '])
def test_create_user_rejects_missing_email(email):
    with pytest.raises(ValueError):
        User.objects.create_user('missing-email', email, 'password')


def test_case_insensitive_email_constraint_rejects_duplicate():
    User.objects.create_user('first', 'person@example.com', 'password')

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(username='second', email='PERSON@example.com')])


def test_database_constraint_rejects_empty_email():
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(username='empty-email', email='')])


def test_save_update_fields_normalizes_email(owner):
    owner.email = ' UPDATED@EXAMPLE.COM '
    owner.save(update_fields={'email'})
    owner.refresh_from_db()

    assert owner.email == 'updated@example.com'


def test_save_update_fields_without_email_preserves_email(owner):
    original_email = owner.email
    owner.display_name = 'Owner'
    owner.save(update_fields={'display_name'})
    owner.refresh_from_db()

    assert owner.email == original_email


def test_default_user_privileges_are_restricted(owner):
    assert owner.is_staff is False
    assert owner.is_superuser is False
    assert owner.groups.count() == 0


def test_profile_field_limits_are_validated(owner):
    owner.display_name = 'x' * 101
    owner.bio = 'x' * 501

    with pytest.raises(ValidationError):
        owner.full_clean()


def test_user_admin_add_form_includes_email():
    profile_fieldset = UserAdmin.add_fieldsets[-1]

    assert 'email' in profile_fieldset[1]['fields']
