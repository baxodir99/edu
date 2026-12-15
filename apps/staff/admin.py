"""Texnik admin (Unfold): rollar va ruxsatlar, jurnal, email kodlar.

Asosiy boshqaruv — admin panel API (`/api/admin/v1`); bu yer zaxira va tekshirish uchun.
"""
from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import AuditLog, EmailCode, Role, RolePermission


class PermissionInline(TabularInline):
    model = RolePermission
    extra = 0
    fields = ("resource", "action")


@admin.register(Role)
class RoleAdmin(ModelAdmin):
    list_display = ("name", "description", "locked")
    readonly_fields = ("locked",)
    inlines = [PermissionInline]

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.locked) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.locked) and super().has_delete_permission(request, obj)


@admin.register(AuditLog)
class AuditLogAdmin(ModelAdmin):
    list_display = ("created_at", "actor", "action", "summary", "ip")
    list_filter = ("action",)
    search_fields = ("summary", "actor__full_name", "actor__phone", "target_id")
    list_select_related = ("actor",)
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EmailCode)
class EmailCodeAdmin(ModelAdmin):
    list_display = ("email", "created_at", "sent", "attempts", "used_at")
    search_fields = ("email",)
    readonly_fields = [f.name for f in EmailCode._meta.fields if f.name != "code_hash"]
    exclude = ("code_hash",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
