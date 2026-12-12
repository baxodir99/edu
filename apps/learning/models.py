"""Nomzodning kursdagi o'qishi. 5-bosqichda darslar progressi va test urinishlari qo'shiladi."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class EnrollmentStatus(models.TextChoices):
    ACTIVE = "active", "O'qimoqda"
    COMPLETED = "completed", "Tugatdi"
    SUSPENDED = "suspended", "O'tolmadi"


class Enrollment(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="nomzod", on_delete=models.PROTECT, related_name="enrollments"
    )
    course = models.ForeignKey(
        "courses.Course", verbose_name="kurs", on_delete=models.PROTECT, related_name="enrollments"
    )
    group = models.ForeignKey(
        "admissions.CourseGroup", verbose_name="guruh", on_delete=models.PROTECT,
        null=True, blank=True, related_name="enrollments", help_text="Tekin kursda bo'sh.",
    )
    status = models.CharField("holati", max_length=10, choices=EnrollmentStatus.choices,
                              default=EnrollmentStatus.ACTIVE)
    completed_at = models.DateTimeField("tugatgan", null=True, blank=True)

    class Meta:
        verbose_name = "o'qish"
        verbose_name_plural = "o'qishlar"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["user", "course"], condition=Q(group__isnull=True),
                                    name="one_open_enrollment_per_course"),
            models.UniqueConstraint(fields=["user", "group"], condition=Q(group__isnull=False),
                                    name="one_enrollment_per_group"),
        ]

    def __str__(self):
        return f"{self.user} — {self.course}"
