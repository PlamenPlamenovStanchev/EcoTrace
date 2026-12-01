import pytest
from django.contrib import admin
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory

from apps.accounts.management.commands.bootstrap_roles import ROLE_PERMISSIONS
from apps.accounts.models import User
from apps.engagement.models import Collection, Comment, ContentReport
from apps.media_assets.models import ObservationImage
from apps.notifications.models import Notification
from apps.observations.models import Category, Observation
from apps.verification.models import ObservationStatusHistory, VerificationReview


pytestmark = pytest.mark.django_db


def _permission_names(group):
    return set(
        group.permissions.values_list('content_type__app_label', 'codename')
    )


def test_bootstrap_roles_creates_exact_permission_sets():
    call_command('bootstrap_roles')

    for group_name, expected_permissions in ROLE_PERMISSIONS.items():
        group = Group.objects.get(name=group_name)
        assert _permission_names(group) == set(expected_permissions)


def test_bootstrap_roles_is_idempotent_and_reconciles_unexpected_permissions():
    call_command('bootstrap_roles')
    expert = Group.objects.get(name='Expert')
    expert.permissions.add(Permission.objects.get(codename='view_user'))

    call_command('bootstrap_roles')

    expert.refresh_from_db()
    assert _permission_names(expert) == set(ROLE_PERMISSIONS['Expert'])
    assert Group.objects.filter(name='Expert').count() == 1
    assert Group.objects.filter(name='Moderator').count() == 1


def test_bootstrap_roles_preserves_unrelated_groups():
    unrelated = Group.objects.create(name='Unrelated')
    unrelated.permissions.add(Permission.objects.get(codename='view_user'))

    call_command('bootstrap_roles')

    unrelated.refresh_from_db()
    assert _permission_names(unrelated) == {('accounts', 'view_user')}


def test_bootstrap_roles_fails_atomically_when_a_permission_is_missing():
    Group.objects.filter(name__in=ROLE_PERMISSIONS).delete()
    Permission.objects.filter(
        content_type__app_label='observations',
        codename='access_review_queue',
    ).delete()

    with pytest.raises(CommandError, match='access_review_queue'):
        call_command('bootstrap_roles')

    assert not Group.objects.filter(name__in=ROLE_PERMISSIONS).exists()


def test_group_membership_keeps_standard_user_privileges(owner):
    call_command('bootstrap_roles')
    owner.groups.add(Group.objects.get(name='Expert'))
    owner.refresh_from_db()

    assert owner.is_staff is False
    assert owner.is_superuser is False
    assert owner.has_perm('observations.access_review_queue') is True
    assert owner.has_perm('engagement.manage_content_reports') is False


@pytest.mark.parametrize(
    'model',
    [
        Observation,
        ObservationImage,
        VerificationReview,
        ObservationStatusHistory,
        Collection,
        Comment,
        ContentReport,
        Notification,
    ],
)
def test_protected_domain_admins_disallow_mutation(model):
    model_admin = admin.site._registry[model]
    request = RequestFactory().get('/admin/')

    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_change_permission(request) is False
    assert model_admin.has_delete_permission(request) is False


def test_category_admin_remains_available_to_administrators():
    model_admin = admin.site._registry[Category]
    request = RequestFactory().get('/admin/')
    request.user = User.objects.create_superuser('admin', 'admin@example.com', 'password')

    assert model_admin.has_add_permission(request) is True
