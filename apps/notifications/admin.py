from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    """Texnik ko'rish: nima yuborilgani va SMS/email holati. Bildirishnomalar faqat hodisalardan yaratiladi."""
    list_display = ("user", "kind", "title", "sms", "email", "read_at", "created_at")
    list_filter = ("kind", "sms", "email")
    search_fields = ("user__full_name", "user__phone", "title")
    list_select_related = ("user",)
    readonly_fields = ("user", "kind", "title", "body", "data", "read_at", "sms", "email", "created_at")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
