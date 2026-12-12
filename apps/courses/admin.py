"""Kontent kiritish: Kurs → Bo'lim (darslar ro'yxati + test sozlamalari) → Dars → Test savollari."""
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, StackedInline, TabularInline

from .models import (
    Course,
    Lesson,
    LessonKind,
    Mentor,
    Module,
    Option,
    Question,
    Quiz,
    RatingSample,
    Requirement,
    Review,
    TranscriptBlock,
)


class SortableInline(TabularInline):
    extra = 0
    ordering_field = "order"
    hide_ordering_field = True


def change_link(obj, label=None):
    url = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])
    return format_html('<a href="{}" class="text-primary-600 underline">{}</a>', url, label or obj)


@admin.register(Mentor)
class MentorAdmin(ModelAdmin):
    list_display = ("name", "position", "user")
    search_fields = ("name", "position", "user__phone")
    autocomplete_fields = ("user",)


class RequirementInline(SortableInline):
    model = Requirement
    fields = ("order", "text", "kind")


class ModuleInline(SortableInline):
    model = Module
    fields = ("order", "title", "duration_label")
    show_change_link = True


@admin.register(Course)
class CourseAdmin(ModelAdmin):
    list_display = ("title", "category", "access", "mentor", "hours", "is_published", "order")
    list_filter = ("access", "category", "is_published")
    list_editable = ("is_published", "order")
    search_fields = ("title", "summary")
    autocomplete_fields = ("mentor",)
    inlines = [RequirementInline, ModuleInline]
    fieldsets = (
        (None, {"fields": ("title", "category", "access", "level", "mentor", "hours", "is_published", "order")}),
        ("Katalog va sahifa", {"fields": ("summary", "cover", "intro_video", "intro_video_url", "description")}),
        ("Ro'yxatlar", {"fields": ("outcomes", "topics")}),
    )


class LessonInline(SortableInline):
    model = Lesson
    fields = ("order", "kind", "title", "duration")
    show_change_link = True


class QuizInline(StackedInline):
    model = Quiz
    extra = 0
    max_num = 1
    fields = ("title", "time_limit", "pass_score", "attempts_allowed", "question_count", "questions_link")
    readonly_fields = ("questions_link",)
    verbose_name = "bo'lim testi (sozlamalar)"

    @admin.display(description="savollar")
    def questions_link(self, obj):
        if not obj.pk:
            return "Saqlangandan keyin savollar qo'shiladi."
        return change_link(obj, f"Savollar: {obj.questions.count()} ta →")


@admin.register(Module)
class ModuleAdmin(ModelAdmin):
    list_display = ("title", "course", "order", "lesson_total")
    list_filter = ("course",)
    search_fields = ("title", "course__title")
    autocomplete_fields = ("course",)
    inlines = [LessonInline, QuizInline]

    @admin.display(description="darslar")
    def lesson_total(self, obj):
        return obj.lessons.count()


class BlockInline(SortableInline):
    model = TranscriptBlock
    fields = ("order", "kind", "title", "text")


class SampleInline(SortableInline):
    model = RatingSample
    fields = ("order", "title", "prompt", "audio", "audio_url", "expert_level")


KIND_FIELDS = {
    LessonKind.VIDEO: ("video", "video_url"),
    LessonKind.DISCUSSION: ("prompt",),
    LessonKind.RATING: ("levels",),
    LessonKind.LIVE: ("live_minutes", "platform"),
}


@admin.register(Lesson)
class LessonAdmin(ModelAdmin):
    list_display = ("title", "kind", "module", "order", "duration")
    list_filter = ("kind", "module__course")
    search_fields = ("title", "module__title")
    autocomplete_fields = ("module",)

    def get_fieldsets(self, request, obj=None):
        main = (None, {"fields": ("module", "kind", "title", "order", "duration")})
        if obj is None:
            # Yangi dars: turi hali tanlanmagan — hammasini ko'rsatamiz.
            extra = [f for fields in KIND_FIELDS.values() for f in fields]
        else:
            extra = list(KIND_FIELDS.get(obj.kind, ()))
        return (main, ("Turiga oid", {"fields": extra})) if extra else (main,)

    def get_inlines(self, request, obj):
        if obj and obj.kind in (LessonKind.RATING, LessonKind.HOMEWORK):
            return [BlockInline, SampleInline]
        return [BlockInline]


class OptionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        alive = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(alive) < 2:
            raise ValidationError("Kamida ikkita variant kerak.")
        if sum(1 for f in alive if f.cleaned_data.get("is_correct")) != 1:
            raise ValidationError("Bitta variant to'g'ri deb belgilanishi kerak.")


class OptionInline(SortableInline):
    model = Option
    formset = OptionFormSet
    fields = ("order", "text", "is_correct")
    extra = 4


@admin.register(Question)
class QuestionAdmin(ModelAdmin):
    list_display = ("text", "quiz", "order")
    list_filter = ("quiz__module__course",)
    search_fields = ("text",)
    autocomplete_fields = ("quiz",)
    inlines = [OptionInline]


class QuestionInline(SortableInline):
    model = Question
    fields = ("order", "text", "option_total")
    readonly_fields = ("option_total",)
    show_change_link = True

    @admin.display(description="variantlar")
    def option_total(self, obj):
        return obj.options.count() if obj.pk else 0


@admin.register(Quiz)
class QuizAdmin(ModelAdmin):
    list_display = ("__str__", "module", "time_limit", "pass_score", "attempts_allowed", "question_total")
    list_filter = ("module__course",)
    search_fields = ("title", "module__title")
    autocomplete_fields = ("module",)
    inlines = [QuestionInline]

    @admin.display(description="savollar")
    def question_total(self, obj):
        return obj.questions.count()


@admin.register(Review)
class ReviewAdmin(ModelAdmin):
    list_display = ("author", "course", "rating", "is_published", "created_at")
    list_filter = ("course", "rating", "is_published")
    list_editable = ("is_published",)
    search_fields = ("author", "text")
    autocomplete_fields = ("user",)
