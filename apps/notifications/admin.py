from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'kind', 'read_at', 'created_at')
    list_filter = ('kind',)
    search_fields = ('recipient__username', 'message', 'target_identifier')
    ordering = ('-created_at',)
    readonly_fields = ('recipient', 'kind', 'message', 'target_identifier', 'read_at', 'deduplication_key', 'created_at')
    list_select_related = ('recipient',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
