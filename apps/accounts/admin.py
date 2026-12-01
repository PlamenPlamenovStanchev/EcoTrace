from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = DjangoUserAdmin.fieldsets + (
        ('Profile', {'fields': ('display_name', 'bio')}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ('Profile', {'fields': ('email', 'display_name', 'bio')}),
    )
    list_display = (
        'username',
        'email',
        'display_name',
        'first_name',
        'last_name',
        'is_staff',
    )
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'groups')
    search_fields = ('username', 'email', 'display_name', 'first_name', 'last_name')
