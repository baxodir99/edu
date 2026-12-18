"""Kontent kiritish (texnik admin): Kurs → Bo'lim (darslar + test sozlamalari) → Dars (turiga qarab material).

Asosiy admin panel — alohida React ilova (`/api/admin/v1`, 9-bosqich). Bu yerda texnik xodim
kontentni kirita oladi va tekshiradi.

Dars turi yaratilgandan keyin o'zgarmaydi: progress dars id'siga bog'lanadi.
"""
from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.contrib.forms.widgets import WysiwygWidget

from .models import (
    AssignmentPart,
    Course,
    Exam,
    ExamOption,
    ExamQuestion,
    ExamSample,
    Lesson,
    LessonAssignment,
    LessonPdf,
    LessonQuiz,
    LessonText,
    LessonType,
    LessonVideo,
    LessonZoom,
    Mentor,
    Module,
    PartMedia,
    QuizOption,
    QuizQuestion,
    QuizQuestionKind,
    Requirement,
    Review,
    SampleMedia,
    Slide,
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
    list_display = ("name", "position", "user", "show_on_landing", "order")
    list_editable = ("show_on_landing", "order")
    list_filter = ("show_on_landing",)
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
    list_display = ("title", "category", "access", "price", "mentor", "hours", "is_published", "order")
    list_filter = ("access", "category", "is_published")
    list_editable = ("is_published", "order")
    search_fields = ("title", "summary")
    autocomplete_fields = ("mentor",)
    inlines = [RequirementInline, ModuleInline]
    fieldsets = (
        (None, {"fields": ("title", "category", "access", "price", "level", "mentor", "hours",
                           "is_published", "order")}),
        ("Katalog va sahifa", {"fields": ("summary", "cover", "intro_video", "intro_video_url", "description")}),
        ("Ro'yxatlar", {"fields": ("outcomes", "topics")}),
    )


class LessonInlineForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:  # turi yaratilgandan keyin o'zgarmaydi
            self.fields["type"].disabled = True


class LessonInline(SortableInline):
    model = Lesson
    form = LessonInlineForm
    fields = ("order", "type", "title", "duration_min", "material_state")
    readonly_fields = ("material_state",)
    show_change_link = True

    @admin.display(description="material")
    def material_state(self, obj):
        if not obj.pk:
            return "—"
        return "✅" if obj.material else "❌ kiritilmagan"


class ExamInline(StackedInline):
    model = Exam
    extra = 0
    max_num = 1
    fields = (("title",), ("question_count", "time_limit_min", "attempts", "pass_score"),
              ("shuffle_questions", "shuffle_options", "no_return"), "bank_link")
    readonly_fields = ("bank_link",)
    verbose_name = "bo'lim testi (sozlamalar)"

    @admin.display(description="savollar banki")
    def bank_link(self, obj):
        if not obj.pk:
            return "Saqlangandan keyin savollar qo'shiladi."
        active = obj.bank.filter(active=True).count()
        warning = f" — kamida {obj.question_count} ta faol savol kerak" if active < obj.question_count else ""
        return change_link(obj, f"Savollar: {active} ta faol{warning} →")


@admin.register(Module)
class ModuleAdmin(ModelAdmin):
    list_display = ("title", "course", "order", "lesson_total")
    list_filter = ("course",)
    search_fields = ("title", "course__title")
    autocomplete_fields = ("course",)
    inlines = [LessonInline, ExamInline]

    @admin.display(description="darslar")
    def lesson_total(self, obj):
        return obj.lessons.count()


# ── Dars materiallari ──

class MaterialInline(StackedInline):
    extra = 1
    max_num = 1
    can_delete = False
    verbose_name_plural = "material"


class LessonTextForm(forms.ModelForm):
    class Meta:
        model = LessonText
        fields = ("body_html", "read_min")
        widgets = {"body_html": WysiwygWidget}


class TextInline(MaterialInline):
    model = LessonText
    form = LessonTextForm


class PdfInline(MaterialInline):
    model = LessonPdf
    fields = ("file", "downloadable", "page_count")
    readonly_fields = ("page_count",)


class SlideInline(SortableInline):
    model = Slide
    fields = ("order", "image", "note")
    extra = 1


class ZoomInline(MaterialInline):
    model = LessonZoom
    fields = ("duration_min", "agenda")


class VideoInline(MaterialInline):
    model = LessonVideo
    fields = ("source", "file", "url", "poster", "duration_sec", "min_watch_pct", "no_seek")


class QuizInline(MaterialInline):
    model = LessonQuiz
    fields = ("instructions", "pass_score", "show_answers", "retake", "questions_link")
    readonly_fields = ("questions_link",)

    @admin.display(description="savollar")
    def questions_link(self, obj):
        if not obj.pk:
            return "Saqlangandan keyin savollar qo'shiladi."
        return change_link(obj, f"Savollar: {obj.questions.count()} ta →")


class AssignmentInline(MaterialInline):
    model = LessonAssignment
    fields = ("instructions", "levels", "needs_review", "max_file_mb", "parts_link")
    readonly_fields = ("parts_link",)

    @admin.display(description="qismlar")
    def parts_link(self, obj):
        if not obj.pk:
            return "Saqlangandan keyin qismlar qo'shiladi."
        return change_link(obj, f"Qismlar: {obj.parts.count()} ta →")


TYPE_INLINES = {
    LessonType.TEXT: [TextInline],
    LessonType.PDF: [PdfInline],
    LessonType.SLIDES: [SlideInline],
    LessonType.ZOOM: [ZoomInline],
    LessonType.ZOOM_VIDEO: [VideoInline],
    LessonType.QUIZ: [QuizInline],
    LessonType.TASK: [AssignmentInline],
}


@admin.register(Lesson)
class LessonAdmin(ModelAdmin):
    list_display = ("title", "type", "module", "order", "duration_min", "has_material")
    list_filter = ("type", "module__course")
    search_fields = ("title", "module__title")
    autocomplete_fields = ("module",)
    fields = ("module", "type", "title", "order", "duration_min")

    @admin.display(description="material", boolean=True)
    def has_material(self, obj):
        return obj.material is not None

    def get_readonly_fields(self, request, obj=None):
        # Turi o'zgarsa — bu yangi dars: progress eski id'ga bog'langan.
        return ("type",) if obj else ()

    def get_inlines(self, request, obj):
        return TYPE_INLINES.get(obj.type, []) if obj else []


# ── Kichik test (dars ichida) ──

class QuizOptionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        kind = self.instance.kind
        alive = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        correct = sum(1 for f in alive if f.cleaned_data.get("is_correct"))
        if kind == QuizQuestionKind.SHORT:
            if alive:
                raise ValidationError("Qisqa javobli savolda variant bo'lmaydi — javob \"to'g'ri javob\" maydonida.")
            return
        if len(alive) < 2:
            raise ValidationError("Kamida ikkita variant kerak.")
        if kind == QuizQuestionKind.SINGLE and correct != 1:
            raise ValidationError("Bitta variant to'g'ri deb belgilanishi kerak.")
        if kind == QuizQuestionKind.MULTI and correct < 1:
            raise ValidationError("Kamida bitta variant to'g'ri deb belgilanishi kerak.")
        if kind == QuizQuestionKind.MATCH and any(not f.cleaned_data.get("match_key", "").strip() for f in alive):
            raise ValidationError("Moslashtirishda har bir variantning juftligi yozilishi kerak.")


class QuizOptionInline(SortableInline):
    model = QuizOption
    formset = QuizOptionFormSet
    fields = ("order", "text", "is_correct", "match_key")
    extra = 4


@admin.register(QuizQuestion)
class QuizQuestionAdmin(ModelAdmin):
    list_display = ("text", "kind", "quiz", "order")
    list_filter = ("kind", "quiz__lesson__module__course")
    search_fields = ("text",)
    autocomplete_fields = ("quiz",)
    fields = ("quiz", "kind", "text", "answer_text", "explain", "order")
    inlines = [QuizOptionInline]


class QuizQuestionInline(SortableInline):
    model = QuizQuestion
    fields = ("order", "kind", "text")
    show_change_link = True


@admin.register(LessonQuiz)
class LessonQuizAdmin(ModelAdmin):
    list_display = ("lesson", "pass_score", "show_answers", "retake")
    search_fields = ("lesson__title",)
    inlines = [QuizQuestionInline]

    def has_add_permission(self, request):
        return False  # dars sahifasidan qo'shiladi


# ── Topshiriq ──

class PartMediaInline(SortableInline):
    model = PartMedia
    fields = ("order", "kind", "file")
    extra = 1


@admin.register(AssignmentPart)
class AssignmentPartAdmin(ModelAdmin):
    list_display = ("title", "assignment", "expert_level", "order")
    search_fields = ("title", "assignment__lesson__title")
    autocomplete_fields = ("assignment",)
    fields = ("assignment", "title", "instruction", "expert_level", "order")
    inlines = [PartMediaInline]


class AssignmentPartInline(SortableInline):
    model = AssignmentPart
    fields = ("order", "title", "expert_level", "media_total")
    readonly_fields = ("media_total",)
    show_change_link = True

    @admin.display(description="fayllar")
    def media_total(self, obj):
        return obj.media.count() if obj.pk else 0


@admin.register(LessonAssignment)
class LessonAssignmentAdmin(ModelAdmin):
    list_display = ("lesson", "levels", "needs_review")
    search_fields = ("lesson__title",)
    inlines = [AssignmentPartInline]

    def has_add_permission(self, request):
        return False


# ── Bo'lim testi (bank) ──

class ExamOptionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        alive = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(alive) < 2:
            raise ValidationError("Kamida ikkita variant kerak.")
        if sum(1 for f in alive if f.cleaned_data.get("is_correct")) != 1:
            raise ValidationError("Bitta variant to'g'ri deb belgilanishi kerak.")


class ExamOptionInline(SortableInline):
    model = ExamOption
    formset = ExamOptionFormSet
    fields = ("order", "text", "is_correct")
    extra = 4


@admin.register(ExamQuestion)
class ExamQuestionAdmin(ModelAdmin):
    list_display = ("text", "exam", "difficulty", "active", "order")
    list_filter = ("difficulty", "active", "exam__module__course")
    list_editable = ("active",)
    search_fields = ("text",)
    autocomplete_fields = ("exam",)
    inlines = [ExamOptionInline]


class ExamQuestionInline(SortableInline):
    model = ExamQuestion
    fields = ("order", "text", "difficulty", "active", "option_total")
    readonly_fields = ("option_total",)
    show_change_link = True

    @admin.display(description="variantlar")
    def option_total(self, obj):
        return obj.options.count() if obj.pk else 0


class ExamSampleInline(SortableInline):
    model = ExamSample
    fields = ("order", "title", "expert_level", "active", "media_total")
    readonly_fields = ("media_total",)
    show_change_link = True
    verbose_name_plural = "namunalar (yakuniy imtihon)"

    @admin.display(description="fayllar")
    def media_total(self, obj):
        return obj.media.count() if obj.pk else 0


@admin.register(Exam)
class ExamAdmin(ModelAdmin):
    """Bo'lim testi (`module`) yoki yakuniy imtihon (`course`) — bittasi tanlanadi. Admin panel API'si asosiy
    (`/courses/{id}/final-exam`); bu yer — texnik."""
    list_display = ("__str__", "module", "course", "question_count", "time_limit_min", "pass_score", "attempts",
                    "active_total")
    list_filter = ("module__course", "course")
    search_fields = ("title", "module__title", "course__title")
    autocomplete_fields = ("module", "course")
    inlines = [ExamQuestionInline, ExamSampleInline]
    fieldsets = (
        (None, {"fields": ("module", "course", "title", ("time_limit_min", "attempts"),
                           ("shuffle_questions", "shuffle_options", "no_return"))}),
        ("Test qismi", {"fields": ("has_test", ("question_count", "pass_score"))}),
        ("Namunalar qismi (yakuniy imtihon)", {"fields": ("has_samples", ("sample_count", "sample_pass_score"),
                                                         ("near_points", "levels"))}),
    )

    @admin.display(description="faol savollar")
    def active_total(self, obj):
        return obj.bank.filter(active=True).count()


class SampleMediaInline(SortableInline):
    model = SampleMedia
    fields = ("order", "kind", "file")
    extra = 1


@admin.register(ExamSample)
class ExamSampleAdmin(ModelAdmin):
    list_display = ("title", "exam", "expert_level", "active", "order")
    list_filter = ("active", "exam__course")
    list_editable = ("active",)
    search_fields = ("title",)
    autocomplete_fields = ("exam",)
    inlines = [SampleMediaInline]


@admin.register(Review)
class ReviewAdmin(ModelAdmin):
    list_display = ("author", "course", "rating", "is_published", "created_at")
    list_filter = ("course", "rating", "is_published")
    list_editable = ("is_published",)
    search_fields = ("author", "text")
    autocomplete_fields = ("user",)
