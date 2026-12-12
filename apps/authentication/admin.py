from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import PhoneCode


@admin.register(PhoneCode)
class PhoneCodeAdmin(ModelAdmin):
    list_display = ("phone", "purpose", "sent", "attempts", "created_at", "used_at")
    list_filter = ("purpose", "sent")
    search_fields = ("phone",)
    readonly_fields = ("id", "phone", "purpose", "sent", "attempts", "ip", "created_at",
                       "expires_at", "used_at")
    exclude = ("code_hash",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
