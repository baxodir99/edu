"""Yuklangan fayllar — faqat ko'rish (yuklash admin panel API'si orqali: `POST /api/admin/v1/uploads`)."""
from django.contrib import admin
from django.template.defaultfilters import filesizeformat
from unfold.admin import ModelAdmin

from .models import Media


@admin.register(Media)
class MediaAdmin(ModelAdmin):
    list_display = ("file_name", "kind", "human_size", "attached", "owner", "created_at")
    list_filter = ("kind", "attached")
    search_fields = ("file_name",)
    readonly_fields = ("file_name", "kind", "file", "size", "page_count", "width", "height", "attached", "owner",
                       "created_at")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="hajmi")
    def human_size(self, obj):
        return filesizeformat(obj.size)
