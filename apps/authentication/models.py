import uuid

from django.db import models
from django.utils import timezone


class CodePurpose(models.TextChoices):
    REGISTER = "register", "Ro'yxatdan o'tish"
    RESET_PASSWORD = "reset_password", "Parolni tiklash"


class PhoneCode(models.Model):
    """Bitta yuborilgan SMS kod. `id` — frontendga beriladigan smsSessionId.

    Kodning o'zi saqlanmaydi, faqat HMAC i. `code_hash` bo'sh bo'lsa — SMS
    ataylab yuborilmagan (masalan, parol tiklashda raqam bazada yo'q) va bu
    yozuv bilan hech qanday kod mos kelmaydi.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField("telefon", max_length=12, db_index=True)
    purpose = models.CharField("maqsad", max_length=20, choices=CodePurpose.choices)
    code_hash = models.CharField(max_length=64, blank=True, editable=False)
    attempts = models.PositiveSmallIntegerField("noto'g'ri urinishlar", default=0)
    sent = models.BooleanField("SMS ketdi", default=False)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    created_at = models.DateTimeField("yaratilgan", default=timezone.now, db_index=True)
    expires_at = models.DateTimeField("amal qiladi")
    used_at = models.DateTimeField("ishlatilgan", null=True, blank=True)

    class Meta:
        verbose_name = "SMS kod"
        verbose_name_plural = "SMS kodlar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.phone} — {self.get_purpose_display()}"

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at
