from django.contrib import admin

from .models import ObservationImage


@admin.register(ObservationImage)
class ObservationImageAdmin(admin.ModelAdmin):
    list_display = ('id', 'observation', 'content_type', 'size', 'processing_status', 'created_at')
    list_filter = ('processing_status', 'content_type')
    search_fields = ('observation__title',)
    ordering = ('created_at',)
    readonly_fields = ('processing_status', 'safe_error', 'created_at', 'updated_at')
    exclude = ('original_key', 'optimized_key', 'thumbnail_key')
    list_select_related = ('observation',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
