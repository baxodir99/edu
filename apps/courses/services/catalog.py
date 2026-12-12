"""Katalog uchun so'rovlar: faqat saytda ko'rinadigan kurslar, kerakli bog'lanishlar bilan."""
from django.db.models import Avg, Count, IntegerField, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce

from ..models import Course, Lesson, Module, Review


def _scalar(queryset, aggregate):
    """Har kurs uchun alohida subquery — JOIN'lar qatorlarni ko'paytirib, o'rtachani buzmasin."""
    return Subquery(queryset.values("course").annotate(value=aggregate).values("value")[:1])


def published_courses():
    lessons = Lesson.objects.filter(module__course=OuterRef("pk")).values("module__course")
    reviews = Review.objects.filter(course=OuterRef("pk"), is_published=True)
    return (
        Course.objects.filter(is_published=True)
        .select_related("mentor")
        .annotate(
            lesson_count=Coalesce(
                Subquery(lessons.annotate(value=Count("pk")).values("value")[:1]), 0,
                output_field=IntegerField(),
            ),
            review_count=Coalesce(_scalar(reviews, Count("pk")), 0, output_field=IntegerField()),
            rating_avg=_scalar(reviews, Avg("rating")),
        )
    )


def course_detail_queryset():
    lessons = Lesson.objects.order_by("order", "created_at")
    modules = Module.objects.select_related("quiz").prefetch_related(Prefetch("lessons", lessons))
    return published_courses().prefetch_related(
        "requirements",
        Prefetch("modules", modules.order_by("order", "created_at")),
        Prefetch("reviews", Review.objects.filter(is_published=True)),
    )


def format_minutes(seconds):
    """Bo'lim hajmi: 4500 → "1 soat 15 daqiqa"."""
    minutes = round(seconds / 60)
    hours, rest = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} soat")
    if rest or not hours:
        parts.append(f"{rest} daqiqa")
    return " ".join(parts)
