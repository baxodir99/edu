"""Jonli dars qatorlarini avtomatik yaratish (services/live.py)."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .services import live


@receiver(post_save, sender="admissions.CourseGroup")
def group_saved(sender, instance, created, raw=False, **kwargs):
    if not raw:
        live.ensure_sessions(instance)


@receiver(post_save, sender="courses.Lesson")
def lesson_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        live.ensure_for_lesson(instance)
