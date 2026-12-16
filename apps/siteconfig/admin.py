from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import SiteConfig
from .services import config as service


@admin.register(SiteConfig)
class SiteConfigAdmin(ModelAdmin):
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not SiteConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from django.core.cache import cache

        cache.delete(service.KEY)
