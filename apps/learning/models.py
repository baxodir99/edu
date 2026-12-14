"""Nomzodning kursdagi o'qishi va guruhdagi jonli darslar. Progress va testlar — 7-bosqichda."""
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


class LiveSession(BaseModel):
    """Guruhda jonli (Zoom) darsning o'tkazilishi: har jonli dars uchun bitta.

    Admin yoki mentor vaqt va havolani qo'yadi (odatda o'sha kuni), dars tugagach
    "O'tkazildi" bosadi. Shundan keyin guruhdagi hamma uchun bu dars o'tilgan
    hisoblanadi — qatnashgan-qatnashmaganidan qat'i nazar (foydalanuvchi qarori,
    2026-12-14). Yozuv ixtiyoriy, ko'rish majburiy emas.
    Qatorlar avtomatik yaratiladi (`signals.py`): guruh yoki jonli dars qo'shilganda.
    """

    group = models.ForeignKey(
        "admissions.CourseGroup", verbose_name="guruh", on_delete=models.CASCADE, related_name="live_sessions"
    )
    lesson = models.ForeignKey(
        "courses.Lesson", verbose_name="jonli dars", on_delete=models.CASCADE, related_name="live_sessions",
        limit_choices_to={"type": "zoom"},
    )
    starts_at = models.DateTimeField("boshlanadi", null=True, blank=True)
    join_url = models.URLField("Zoom havolasi", max_length=500, blank=True,
                               help_text="Darsdan oldin qo'yiladi. Nomzodlarga dars o'tkazilguncha ko'rinadi.")
    recording_url = models.URLField("yozuv havolasi", max_length=500, blank=True,
                                    help_text="Ixtiyoriy. Ko'rish majburiy emas.")
    held_at = models.DateTimeField("o'tkazildi", null=True, blank=True, editable=False)
    held_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="belgiladi", on_delete=models.SET_NULL,
        null=True, blank=True, editable=False, related_name="+",
    )

    class Meta:
        verbose_name = "jonli dars (guruhda)"
        verbose_name_plural = "jonli darslar"
        ordering = ("lesson__module__order", "lesson__order")
        constraints = [models.UniqueConstraint(fields=["group", "lesson"], name="one_session_per_live_lesson")]

    def __str__(self):
        return f"{self.lesson.module.order}-bo'lim · {self.lesson.title}"

    @property
    def is_held(self):
        return self.held_at is not None


class LessonProgress(BaseModel):
    """Nomzodning bitta darsdagi izi. Holat (locked/current/completed) saqlanmaydi —
    har so'rovda `services/progress.recompute()` hisoblaydi.

    `opened_at` — dars bir marta ochilgan bo'lsa, kurs o'zgarsa ham qayta yopilmaydi.
    `completed_at` — bir marta bajarilgan dars bajarilgan bo'lib qoladi (bo'lim testi
    qayta ko'rish siklida 7b nollaydi).
    """

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="progress")
    lesson = models.ForeignKey("courses.Lesson", verbose_name="dars", on_delete=models.CASCADE, related_name="+")
    opened_at = models.DateTimeField("ochilgan", null=True, blank=True)
    completed_at = models.DateTimeField("bajarilgan", null=True, blank=True)
    watched_seconds = models.PositiveIntegerField("ko'rilgan (soniya)", default=0)
    last_progress_at = models.DateTimeField("oxirgi video so'rovi", null=True, blank=True)
    pages_viewed = models.PositiveIntegerField("ko'rilgan sahifalar", default=0)
    slides_viewed = models.PositiveIntegerField("ko'rilgan slaydlar", default=0)
    read_at = models.DateTimeField("\"O'qib chiqdim\"", null=True, blank=True)

    class Meta:
        verbose_name = "dars progressi"
        verbose_name_plural = "darslar progressi"
        constraints = [models.UniqueConstraint(fields=["enrollment", "lesson"], name="one_progress_per_lesson")]

    def __str__(self):
        return f"{self.lesson.module.order}-bo'lim · {self.lesson.title}"
