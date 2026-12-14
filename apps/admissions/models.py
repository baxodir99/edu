"""Qabul: guruh (kursning oqimi) va ariza."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.common.models import BaseModel
from apps.common.storage import get_private_storage
from apps.common.validators import document_extension, max_file_size
from apps.courses.models import Course, CourseAccess


class CourseGroup(BaseModel):
    """Pullik kursning bitta oqimi: sanalar, o'rinlar, ariza qabul muddati. Narx — kursda."""

    course = models.ForeignKey(
        Course, verbose_name="kurs", on_delete=models.PROTECT, related_name="groups",
        limit_choices_to={"access": CourseAccess.GROUP},
    )
    title = models.CharField("nomi", max_length=255, help_text="Masalan: Speaking — sentabr 2027.")
    starts_on = models.DateField("boshlanadi")
    ends_on = models.DateField("tugaydi")
    capacity = models.PositiveIntegerField("o'rinlar soni", validators=[MinValueValidator(1)])
    admission_opens_at = models.DateTimeField("ariza qabuli boshlanadi")
    admission_closes_at = models.DateTimeField("ariza qabuli tugaydi")
    is_published = models.BooleanField("saytda ko'rinadi", default=False)
    mentors = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name="mentorlar", blank=True, related_name="mentored_groups",
        limit_choices_to={"role": "mentor"},
        help_text="Jonli darsni o'tkazadi, qatnashuv va topshiriqlarni tekshiradi. Bir nechta bo'lishi mumkin.",
    )

    class Meta:
        verbose_name = "guruh"
        verbose_name_plural = "guruhlar"
        ordering = ("-starts_on",)

    def __str__(self):
        return self.title

    def clean(self):
        errors = {}
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            errors["ends_on"] = "Tugash sanasi boshlanishidan oldin bo'lmasin."
        if self.admission_opens_at and self.admission_closes_at and self.admission_closes_at <= self.admission_opens_at:
            errors["admission_closes_at"] = "Qabul tugashi boshlanishidan keyin bo'lsin."
        if self.course_id and self.course.access != CourseAccess.GROUP:
            errors["course"] = "Guruh faqat pullik (guruh) kursga ochiladi. Tekin kursga nomzod o'zi yoziladi."
        if errors:
            raise ValidationError(errors)

    def admission_open(self, now=None):
        now = now or timezone.now()
        return self.is_published and self.admission_opens_at <= now < self.admission_closes_at

    @property
    def paid_count(self):
        """Joy to'ldi = to'laganlar soni o'rinlarga yetdi (to'lov 4-bosqichda belgilanadi)."""
        return self.applications.filter(paid_at__isnull=False).count()


class ApplicationStatus(models.TextChoices):
    PENDING = "pending", "Ko'rib chiqilmoqda"
    APPROVED = "approved", "Tasdiqlangan"
    REJECTED = "rejected", "Rad etilgan"


ACTIVE_STATUSES = (ApplicationStatus.PENDING, ApplicationStatus.APPROVED)


class CloseReason(models.TextChoices):
    """Ariza nima sababdan avtomatik yopilgani. Admin rad etsa — bo'sh."""

    FULL = "full", "Joylar to'ldi"
    CLOSED = "closed", "Qabul muddati tugadi"
    EXPIRED = "expired", "To'lov muddati o'tdi"


# Shu sabab bilan yopilgan, ilgari tasdiqlangan ariza joy ochilsa qayta invoice oladi
REOPENABLE = (CloseReason.FULL, CloseReason.CLOSED, CloseReason.EXPIRED)


class Application(BaseModel):
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="nomzod", on_delete=models.PROTECT, related_name="applications"
    )
    group = models.ForeignKey(CourseGroup, verbose_name="guruh", on_delete=models.PROTECT, related_name="applications")
    status = models.CharField("holati", max_length=10, choices=ApplicationStatus.choices,
                              default=ApplicationStatus.PENDING)
    reject_reason = models.TextField("rad etish sababi", blank=True, help_text="Nomzodga ko'rsatiladi.")
    language_certificate = models.FileField(
        "til sertifikati", upload_to="applications/certificates/%Y/%m/", blank=True,
        storage=get_private_storage,
        validators=[document_extension, max_file_size],
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="ko'rib chiqdi", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )
    reviewed_at = models.DateTimeField("ko'rib chiqilgan", null=True, blank=True)
    approved_at = models.DateTimeField(
        "tasdiqlangan", null=True, blank=True, editable=False,
        help_text="Avtomatik rad etilganda ham saqlanadi — joy ochilsa qayta invoice olish huquqi shundan.",
    )
    closed_reason = models.CharField("avtomatik yopilish sababi", max_length=10, choices=CloseReason.choices,
                                     blank=True, editable=False)
    paid_at = models.DateTimeField("to'langan", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "ariza"
        verbose_name_plural = "arizalar"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["candidate", "group"], condition=Q(status__in=ACTIVE_STATUSES),
                name="one_active_application_per_group",
            )
        ]

    def __str__(self):
        return f"{self.candidate} — {self.group}"
