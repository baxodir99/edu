"""Talaba bildirishnomalari (foydalanuvchi qarori, 2026-12-16): sayt ichida doim, ba'zilari SMS va/yoki email bilan.
Sozlama sahifasi yo'q — hammasi majburiy; kanalni butunlay o'chirish faqat `.env` dan (`NOTIFY_SMS`, `NOTIFY_EMAIL`).
"""
from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Kind(models.TextChoices):
    LIVE_REMINDER = "live_reminder", "Jonli dars eslatmasi"
    TASK_REVIEWED = "task_reviewed", "Topshiriq tekshirildi"
    CERTIFICATE_ISSUED = "certificate_issued", "Sertifikat berildi"


# hodisa → tashqi kanallar (sayt ichidagisi doim)
CHANNELS = {
    Kind.LIVE_REMINDER: ("sms",),
    Kind.TASK_REVIEWED: ("email",),
    Kind.CERTIFICATE_ISSUED: ("sms", "email"),
}


class Delivery(models.TextChoices):
    SENT = "sent", "Yuborildi"
    FAILED = "failed", "Xato"
    SKIPPED = "skipped", "Yuborilmadi (o'chirilgan yoki manzil yo'q)"


class Notification(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="talaba", on_delete=models.CASCADE,
                             related_name="notifications")
    kind = models.CharField("turi", max_length=20, choices=Kind.choices)
    title = models.CharField("sarlavha", max_length=255)
    body = models.TextField("matn")
    data = models.JSONField("bog'liq obyektlar", default=dict, blank=True,
                            help_text="Frontend havola uchun: courseId, lessonId, certificateId...")
    read_at = models.DateTimeField("o'qildi", null=True, blank=True)
    sms = models.CharField("SMS", max_length=7, choices=Delivery.choices, blank=True)
    email = models.CharField("email", max_length=7, choices=Delivery.choices, blank=True)

    class Meta:
        verbose_name = "bildirishnoma"
        verbose_name_plural = "bildirishnomalar"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["user", "read_at"], name="notification_user_read")]

    def __str__(self):
        return f"{self.user} — {self.title}"
