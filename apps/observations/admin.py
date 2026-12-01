from django.contrib import admin

from .models import Category, Observation, Tag


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'sensitive_location', 'is_active')
    list_filter = ('sensitive_location', 'is_active')
    search_fields = ('name', 'slug', 'description')
    ordering = ('name',)
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    search_fields = ('name', 'slug')
    ordering = ('name',)
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Observation)
class ObservationAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'owner',
        'category',
        'status',
        'observed_at',
        'is_hidden',
        'created_at',
    )
    list_filter = ('status', 'category', 'is_hidden')
    search_fields = ('title', 'description', 'owner__username', 'category__name')
    ordering = ('-created_at',)
    readonly_fields = ('created_at', 'updated_at')
    filter_horizontal = ('tags',)
    list_select_related = ('owner', 'category', 'assigned_expert')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
