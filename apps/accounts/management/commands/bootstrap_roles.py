from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


ROLE_PERMISSIONS = {
    'Expert': (
        ('observations', 'access_review_queue'),
        ('observations', 'claim_observation_review'),
        ('observations', 'decide_observation_verification'),
    ),
    'Moderator': (
        ('observations', 'moderate_observation_visibility'),
        ('observations', 'manage_categories'),
        ('observations', 'view_category'),
        ('observations', 'add_category'),
        ('observations', 'change_category'),
        ('engagement', 'manage_content_reports'),
        ('engagement', 'view_contentreport'),
    ),
}


class Command(BaseCommand):
    help = (
        'Create or reconcile the project-managed Expert and Moderator groups. '
        'Unexpected permissions on these groups are removed.'
    )

    @transaction.atomic
    def handle(self, *args, **options):
        resolved_permissions = {}
        for group_name, permission_identifiers in ROLE_PERMISSIONS.items():
            permissions = []
            for app_label, codename in permission_identifiers:
                try:
                    permission = Permission.objects.select_for_update().get(
                        content_type__app_label=app_label,
                        codename=codename,
                    )
                except Permission.DoesNotExist as error:
                    raise CommandError(
                        f'Required permission {app_label}.{codename} does not exist. '
                        'Apply migrations before running bootstrap_roles.'
                    ) from error
                permissions.append(permission)
            resolved_permissions[group_name] = permissions

        reconciled_groups = []
        for group_name, permissions in resolved_permissions.items():
            group, _ = Group.objects.select_for_update().get_or_create(name=group_name)
            group.permissions.set(permissions)
            reconciled_groups.append((group_name, len(permissions)))

        for group_name, permission_count in reconciled_groups:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Reconciled {group_name} with {permission_count} permissions.'
                )
            )
