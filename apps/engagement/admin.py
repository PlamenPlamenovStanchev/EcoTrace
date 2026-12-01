from django.contrib import admin

from .models import Collection, Comment, ContentReport


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'updated_at')
    search_fields = ('name', 'description', 'owner__username')
    ordering = ('-updated_at', 'name')
    readonly_fields = ('created_at', 'updated_at')
    filter_horizontal = ('observations',)
    list_select_related = ('owner',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('id', 'observation', 'author', 'is_moderated', 'created_at')
    list_filter = ('is_moderated',)
    search_fields = ('body', 'author__username', 'observation__title')
    ordering = ('created_at',)
    readonly_fields = ('created_at', 'updated_at')
    list_select_related = ('observation', 'author')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = ('observation', 'reporter', 'reason', 'status', 'resolver', 'created_at')
    list_filter = ('reason', 'status')
    search_fields = ('observation__title', 'reporter__username', 'details')
    ordering = ('-created_at',)
    readonly_fields = (
        'reporter',
        'observation',
        'reason',
        'details',
        'status',
        'resolver',
        'created_at',
        'updated_at',
    )
    list_select_related = ('observation', 'reporter', 'resolver')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
