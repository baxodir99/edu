"""Guruhdagi jonli darslar: qatorlarni yaratish va "O'tkazildi" belgisi.

Qoida (foydalanuvchi, 2026-12-14): jonli dars guruhda bir marta o'tadi; uni
mentor yoki admin o'tkazadi va tugagach "O'tkazildi" bosadi. Shundan keyin dars
guruhdagi hamma uchun o'tilgan — zanjirda keyingi darslar ochiladi (7-bosqich).
"""
from django.utils import timezone

from apps.accounts.models import Role
from apps.courses.models import LessonType

from ..models import LiveSession


def ensure_sessions(group):
    """Kursning har jonli darsiga guruhda qator bo'lsin. Qaytaradi: yangi qatorlar soni."""
    from apps.courses.models import Lesson

    lessons = Lesson.objects.filter(module__course_id=group.course_id, type=LessonType.ZOOM)
    existing = set(LiveSession.objects.filter(group=group).values_list("lesson_id", flat=True))
    missing = [LiveSession(group=group, lesson=lesson) for lesson in lessons if lesson.pk not in existing]
    LiveSession.objects.bulk_create(missing, ignore_conflicts=True)
    return len(missing)


def ensure_for_lesson(lesson):
    """Kursga yangi jonli dars qo'shilsa — kursning tugamagan guruhlariga qator."""
    from apps.admissions.models import CourseGroup

    if lesson.type != LessonType.ZOOM:
        return 0
    today = timezone.localdate()
    groups = CourseGroup.objects.filter(course_id=lesson.module.course_id, ends_on__gte=today)
    rows = [LiveSession(group=group, lesson=lesson) for group in groups]
    LiveSession.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def can_manage(user, session):
    """Admin — har qanday guruhda; mentor — faqat o'z guruhida."""
    if user.role == Role.ADMIN or user.is_superuser:
        return True
    return user.role == Role.MENTOR and session.group.mentors.filter(pk=user.pk).exists()


def mark_held(session, user):
    """Qaytaradi: o'zgardimi."""
    if session.held_at:
        return False
    session.held_at, session.held_by = timezone.now(), user
    session.save(update_fields=["held_at", "held_by", "updated_at"])
    return True


def unmark_held(session):
    """Xato bosilgan bo'lsa. Ochilib ketgan darslar yopilmaydi — 7-bosqich qoidasi:
    nomzod o'tgan joyi qayta qulflanmaydi."""
    if not session.held_at:
        return False
    session.held_at, session.held_by = None, None
    session.save(update_fields=["held_at", "held_by", "updated_at"])
    return True
