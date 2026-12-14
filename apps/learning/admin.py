from django.contrib import admin, messages
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action

from .models import Enrollment, LessonProgress, LiveSession
from .services import live


class LessonProgressInline(TabularInline):
    """Faqat ko'rish: holatni server hisoblaydi (services/progress.py)."""

    model = LessonProgress
    extra = 0
    can_delete = False
    fields = ("lesson_label", "opened_at", "completed_at", "watched_seconds", "pages_viewed", "slides_viewed",
              "read_at")
    readonly_fields = fields
    verbose_name_plural = "darslar progressi"

    def get_queryset(self, request):
        return (super().get_queryset(request).select_related("lesson__module")
                .order_by("lesson__module__order", "lesson__order"))

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="dars")
    def lesson_label(self, obj):
        return f"{obj.lesson.module.order}-bo'lim · {obj.lesson.title}"


@admin.register(Enrollment)
class EnrollmentAdmin(ModelAdmin):
    inlines = [LessonProgressInline]
    list_display = ("user", "course", "group", "status", "created_at")
    list_filter = ("status", "course", "group")
    search_fields = ("user__full_name", "user__phone")
    autocomplete_fields = ("user", "course", "group")
    list_select_related = ("user", "course", "group")


@admin.register(LiveSession)
class LiveSessionAdmin(ModelAdmin):
    """Jonli darslar: vaqt, havola, "O'tkazildi". Qatorlar avtomatik yaratiladi."""

    list_display = ("lesson_title", "module", "group", "starts_at", "has_link", "held")
    list_filter = ("group__course", "group", ("held_at", admin.EmptyFieldListFilter))
    search_fields = ("lesson__title", "group__title")
    list_select_related = ("lesson__module", "group")
    fields = ("group", "lesson", "starts_at", "join_url", "recording_url", "held_at", "held_by")
    readonly_fields = ("group", "lesson", "held_at", "held_by")
    actions = ["mark_held", "unmark_held"]
    actions_detail = ["mark_held_detail"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="jonli dars", ordering="lesson__title")
    def lesson_title(self, obj):
        return obj.lesson.title

    @admin.display(description="bo'lim")
    def module(self, obj):
        return obj.lesson.module.title

    @admin.display(description="havola", boolean=True)
    def has_link(self, obj):
        return bool(obj.join_url)

    @admin.display(description="o'tkazildi", boolean=True, ordering="held_at")
    def held(self, obj):
        return obj.is_held

    @action(description="O'tkazildi deb belgilash")
    def mark_held(self, request, queryset):
        done = sum(live.mark_held(session, request.user) for session in queryset)
        self.message_user(request, f"O'tkazildi: {done}. Guruhda keyingi darslar ochiladi.", messages.SUCCESS)

    @action(description="Belgini olib tashlash (xato bosilgan bo'lsa)")
    def unmark_held(self, request, queryset):
        done = sum(live.unmark_held(session) for session in queryset)
        self.message_user(request, f"Belgi olindi: {done}. Ochilib ketgan darslar yopilmaydi.", messages.WARNING)

    @action(description="O'tkazildi", url_path="mark-held")
    def mark_held_detail(self, request, object_id):
        from django.shortcuts import redirect

        session = LiveSession.objects.get(pk=object_id)
        if live.mark_held(session, request.user):
            self.message_user(request, "O'tkazildi deb belgilandi.", messages.SUCCESS)
        return redirect(request.META.get("HTTP_REFERER") or "..")
