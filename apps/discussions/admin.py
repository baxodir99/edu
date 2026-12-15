"""Muhokamalar — texnik ko'rinish. Asosiy ish admin panel API'sida (`/api/admin/v1/discussions`)."""
from django.contrib import admin, messages
from unfold.admin import ModelAdmin
from unfold.decorators import action

from .models import GroupChat, Message, MessageReport
from .services import chat as service


@admin.register(GroupChat)
class GroupChatAdmin(ModelAdmin):
    list_display = ("group", "closed_at", "message_count")
    list_filter = ("closed_at",)
    search_fields = ("group__title",)
    readonly_fields = ("group", "closed_at", "closed_by")
    fields = readonly_fields
    actions = ["close_chats", "reopen_chats"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="xabarlar")
    def message_count(self, obj):
        return obj.messages.filter(deleted_at__isnull=True).count()

    @action(description="Yopish (yozib bo'lmaydi)")
    def close_chats(self, request, queryset):
        done = sum(service.close(chat, request.user) for chat in queryset)
        self.message_user(request, f"Yopildi: {done}", messages.SUCCESS)

    @action(description="Qayta ochish")
    def reopen_chats(self, request, queryset):
        done = sum(service.reopen(chat) for chat in queryset)
        self.message_user(request, f"Ochildi: {done}", messages.SUCCESS)


@admin.register(Message)
class MessageAdmin(ModelAdmin):
    list_display = ("short_text", "author", "chat", "created_at", "hidden_at", "deleted_at")
    list_filter = ("chat__group", "hidden_at", "deleted_at")
    search_fields = ("text", "author__full_name", "author__phone")
    list_select_related = ("author", "chat__group")
    readonly_fields = ("chat", "author", "text", "reply_to", "created_at", "pinned_at", "hidden_at", "hidden_by",
                       "deleted_at", "deleted_by")
    fields = readonly_fields
    actions = ["hide_messages", "unhide_messages"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="matn")
    def short_text(self, obj):
        return obj.text[:80]

    @action(description="Yashirish")
    def hide_messages(self, request, queryset):
        done = sum(service.set_hidden(m, request.user, True) for m in queryset)
        self.message_user(request, f"Yashirildi: {done}", messages.SUCCESS)

    @action(description="Qayta ko'rsatish")
    def unhide_messages(self, request, queryset):
        done = sum(service.set_hidden(m, request.user, False) for m in queryset)
        self.message_user(request, f"Ko'rsatildi: {done}", messages.SUCCESS)


@admin.register(MessageReport)
class MessageReportAdmin(ModelAdmin):
    list_display = ("message", "reporter", "reason", "status", "created_at")
    list_filter = ("status", "reason")
    list_select_related = ("message__author", "reporter")
    readonly_fields = ("message", "reporter", "reason", "comment", "status", "resolved_by", "resolved_at")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
