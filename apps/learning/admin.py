from django.contrib import admin, messages
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action

from .models import Attendance, Enrollment, LessonProgress, LiveSession
from .services import live


class AttendanceInline(TabularInline):
    """Qatnashuv — odatda admin panel (API) orqali mentor belgilaydi; bu yerda ko'rish/tuzatish."""

    model = Attendance
    extra = 0
    fields = ("enrollment", "attended", "minutes", "marked_by")
    readonly_fields = ("enrollment", "marked_by")

    def has_add_permission(self, request, obj=None):
        return False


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
    inlines = [AttendanceInline]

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


# ---------------------------------------------------------------- 7b: baholash

from django import forms  # noqa: E402
from unfold.widgets import UnfoldAdminSelectWidget  # noqa: E402

from .models import (  # noqa: E402
    ExamAnswer, ExamAttempt, ExamGrant, QuizSubmission, SampleRating, TaskAnswer, TaskStatus, TaskSubmission,
)
from .services import assessments  # noqa: E402

REVIEW_CHOICES = [("", "— o'zgartirmaslik —"), ("accept", "Qabul qilish"), ("return", "Qaytarish (izoh bilan)")]


class TaskReviewForm(forms.ModelForm):
    decision = forms.ChoiceField(label="Qaror", choices=REVIEW_CHOICES, required=False,
                                 widget=UnfoldAdminSelectWidget)

    class Meta:
        model = TaskSubmission
        fields = ("mentor_comment",)

    def clean(self):
        data = super().clean()
        if data.get("decision") == "return" and not (data.get("mentor_comment") or "").strip():
            self.add_error("mentor_comment", "Qaytarishda izoh yozing — talaba nimani tuzatishini bilsin.")
        return data


class TaskAnswerInline(TabularInline):
    model = TaskAnswer
    extra = 0
    can_delete = False
    fields = ("part", "level", "expert", "comment")
    readonly_fields = fields
    verbose_name_plural = "qismlar"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="ekspert")
    def expert(self, obj):
        return obj.part.expert_level


@admin.register(TaskSubmission)
class TaskSubmissionAdmin(ModelAdmin):
    """Topshiriq javoblari: mentor/admin qabul qiladi yoki izoh bilan qaytaradi."""

    form = TaskReviewForm
    inlines = [TaskAnswerInline]
    list_display = ("candidate", "lesson_title", "group", "status", "submitted_at", "reviewed_at")
    list_filter = ("status", "enrollment__group", "enrollment__course")
    search_fields = ("enrollment__user__full_name", "enrollment__user__phone", "lesson__title")
    list_select_related = ("enrollment__user", "enrollment__group", "lesson")
    readonly_fields = ("enrollment", "lesson", "status", "text", "submitted_at", "reviewed_by", "reviewed_at")
    fieldsets = (
        (None, {"fields": ("enrollment", "lesson", "status", "submitted_at", "text")}),
        ("Tekshiruv", {"fields": ("decision", "mentor_comment", "reviewed_by", "reviewed_at")}),
    )
    actions = ["accept_selected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="talaba", ordering="enrollment__user__full_name")
    def candidate(self, obj):
        return obj.enrollment.user.full_name

    @admin.display(description="dars")
    def lesson_title(self, obj):
        return obj.lesson.title

    @admin.display(description="guruh")
    def group(self, obj):
        return obj.enrollment.group or "—"

    def save_model(self, request, obj, form, change):
        decision = form.cleaned_data.get("decision")
        if decision:
            assessments.review_task(obj, request.user, decision == "accept", form.cleaned_data["mentor_comment"])

    @action(description="Tanlanganlarni qabul qilish")
    def accept_selected(self, request, queryset):
        done = 0
        for submission in queryset.exclude(status=TaskStatus.ACCEPTED):
            assessments.review_task(submission, request.user, True)
            done += 1
        self.message_user(request, f"Qabul qilindi: {done}.", messages.SUCCESS)


@admin.register(QuizSubmission)
class QuizSubmissionAdmin(ModelAdmin):
    list_display = ("candidate", "lesson", "score", "passed", "created_at")
    list_filter = ("passed", "enrollment__group")
    search_fields = ("enrollment__user__full_name", "enrollment__user__phone")
    list_select_related = ("enrollment__user", "lesson")
    readonly_fields = ("enrollment", "lesson", "correct", "total", "score", "passed", "wrong_question_ids",
                       "answers", "created_at")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="talaba", ordering="enrollment__user__full_name")
    def candidate(self, obj):
        return obj.enrollment.user.full_name


class ExamAnswerInline(TabularInline):
    model = ExamAnswer
    extra = 0
    can_delete = False
    fields = ("question", "option", "correct", "answered_at")
    readonly_fields = fields
    verbose_name_plural = "javoblar"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="to'g'ri", boolean=True)
    def correct(self, obj):
        return obj.option.is_correct


class SampleRatingInline(TabularInline):
    model = SampleRating
    extra = 0
    can_delete = False
    fields = ("sample", "level", "expert", "answered_at")
    readonly_fields = fields
    verbose_name_plural = "namunalar baholari"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="rasmiy baho")
    def expert(self, obj):
        return obj.sample.expert_level


@admin.register(ExamAttempt)
class ExamAttemptAdmin(ModelAdmin):
    inlines = [ExamAnswerInline, SampleRatingInline]
    list_display = ("candidate", "exam", "cycle", "score", "sample_score", "passed", "started_at", "submitted_at",
                    "auto_submitted")
    list_filter = ("passed", "cycle", "enrollment__group")
    search_fields = ("enrollment__user__full_name", "enrollment__user__phone")
    list_select_related = ("enrollment__user", "exam__module")
    readonly_fields = ("enrollment", "exam", "cycle", "started_at", "deadline", "submitted_at", "auto_submitted",
                       "correct", "total", "score", "sample_points", "sample_total", "sample_score", "passed")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="talaba", ordering="enrollment__user__full_name")
    def candidate(self, obj):
        return obj.enrollment.user.full_name


@admin.register(ExamGrant)
class ExamGrantAdmin(ModelAdmin):
    """Admin panel API'sidan beriladi (`/candidates/{id}/extra-attempt`); bu yerda — ko'rish va o'chirish."""
    list_display = ("candidate", "exam", "cycle", "extra", "reason", "granted_by", "created_at")
    list_filter = ("enrollment__group",)
    search_fields = ("enrollment__user__full_name", "enrollment__user__phone")
    list_select_related = ("enrollment__user", "exam__module", "granted_by")
    readonly_fields = ("enrollment", "exam", "cycle", "extra", "reason", "granted_by", "created_at")
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="talaba", ordering="enrollment__user__full_name")
    def candidate(self, obj):
        return obj.enrollment.user.full_name
