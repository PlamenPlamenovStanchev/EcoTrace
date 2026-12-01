from django.contrib import admin

from .models import ObservationStatusHistory, VerificationReview


@admin.register(VerificationReview)
class VerificationReviewAdmin(admin.ModelAdmin):
    list_display = ('observation', 'expert', 'decision', 'created_at')
    list_filter = ('decision',)
    search_fields = ('observation__title', 'expert__username')
    ordering = ('-created_at',)
    readonly_fields = ('observation', 'expert', 'decision', 'rationale', 'created_at')
    list_select_related = ('observation', 'expert')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ObservationStatusHistory)
class ObservationStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('observation', 'from_status', 'to_status', 'actor', 'timestamp')
    list_filter = ('from_status', 'to_status')
    search_fields = ('observation__title', 'actor__username')
    ordering = ('-timestamp',)
    readonly_fields = ('observation', 'actor', 'from_status', 'to_status', 'reason', 'timestamp')
    list_select_related = ('observation', 'actor')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
