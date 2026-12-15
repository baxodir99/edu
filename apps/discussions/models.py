"""Muhokama — guruh chati (foydalanuvchi qarori, 2026-12-15).

- bitta guruhga bitta chat (`GroupChat`); dars turi emas;
- guruh talabalari va mentorlari (hamda "muhokamalar" ruxsati bor xodimlar) yozadi; xodim xabari
  "Mentor" belgisi bilan ko'rinadi;
- guruh darslari tugab sertifikat berilgach chat yopiladi (`closed_at`) — o'qish mumkin, yozib bo'lmaydi.
  Hozircha admin qo'lda yopadi; 10-bosqichda sertifikat berilganda `services.chat.close()` chaqiriladi;
- moderatsiya: mahkamlash, yashirish (talabalarga ko'rinmaydi), o'chirish, shikoyatlar.
"""
from django.conf import settings
from django.db import models

from apps.common.models import BaseModel

TEXT_MAX = 2000


class GroupChat(BaseModel):
    group = models.OneToOneField("admissions.CourseGroup", verbose_name="guruh", on_delete=models.CASCADE,
                                 related_name="chat")
    closed_at = models.DateTimeField("yopilgan", null=True, blank=True,
                                     help_text="Yopilgach o'qish mumkin, yozib bo'lmaydi.")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="yopgan", on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "guruh chati"
        verbose_name_plural = "guruh chatlari"

    def __str__(self):
        return f"{self.group} — chat"

    @property
    def is_closed(self):
        return self.closed_at is not None


class Message(BaseModel):
    chat = models.ForeignKey(GroupChat, verbose_name="chat", on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="muallif", on_delete=models.PROTECT,
                               related_name="chat_messages")
    text = models.TextField("matn", max_length=TEXT_MAX)
    reply_to = models.ForeignKey("self", verbose_name="javob", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="replies")
    pinned_at = models.DateTimeField("mahkamlangan", null=True, blank=True)
    pinned_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="mahkamlagan", on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name="+")
    hidden_at = models.DateTimeField("yashirilgan", null=True, blank=True,
                                     help_text="Talabalarga ko'rinmaydi; xodimlar ko'radi.")
    hidden_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="yashirgan", on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name="+")
    deleted_at = models.DateTimeField("o'chirilgan", null=True, blank=True)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="o'chirgan", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "xabar"
        verbose_name_plural = "xabarlar"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["chat", "created_at"], name="chat_message_time")]

    def __str__(self):
        return f"{self.author}: {self.text[:40]}"


class ReportReason(models.TextChoices):
    SPAM = "spam", "Reklama / spam"
    OFFTOPIC = "offtopic", "Mavzudan tashqari"
    ABUSE = "abuse", "Haqorat"
    OTHER = "other", "Boshqa"


class ReportStatus(models.TextChoices):
    OPEN = "open", "Ko'rib chiqilmagan"
    ACCEPTED = "accepted", "Xabar o'chirildi / yashirildi"
    REJECTED = "rejected", "Rad etildi"


class MessageReport(BaseModel):
    message = models.ForeignKey(Message, verbose_name="xabar", on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="shikoyatchi", on_delete=models.CASCADE,
                                 related_name="+")
    reason = models.CharField("sabab", max_length=10, choices=ReportReason.choices)
    comment = models.CharField("izoh", max_length=500, blank=True)
    status = models.CharField("holati", max_length=10, choices=ReportStatus.choices, default=ReportStatus.OPEN)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="ko'rib chiqdi", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    resolved_at = models.DateTimeField("ko'rib chiqilgan", null=True, blank=True)

    class Meta:
        verbose_name = "shikoyat"
        verbose_name_plural = "shikoyatlar"
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=["message", "reporter"], name="one_report_per_user")]

    def __str__(self):
        return f"{self.reporter} → {self.message_id} ({self.get_reason_display()})"
