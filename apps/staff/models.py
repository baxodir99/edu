"""Xodimlar: dinamik rollar, ruxsatlar matritsasi, amallar jurnali, email orqali kirish kodi.

Qarorlar (foydalanuvchi, 2026-12-15):
- "Super admin" (locked) — bosh admin: hamma narsa; roli o'zgartirilmaydi va o'chirilmaydi;
- boshqa rollarni admin o'zi yaratadi (bo'lim × ko'rish/yaratish/o'zgartirish/o'chirish) — adminga
  yordamchilar: masalan, faqat arizalarni ko'radi yoki guruhlarni nazorat qiladi. Rol ruxsati HAMMA
  guruhga amal qiladi;
- mentor — rol EMAS: admin xodimni guruhga mentor qilib biriktiradi (`CourseGroup.mentors`), shu guruh
  unga ko'rinadi va u yerda baholaydi (`access.MENTOR_PERMISSIONS`). Rolsiz xodim ham mentor bo'la oladi;
- kirish: email → emailga kod → tasdiqlash (parol bilan kirish ham bor).
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.models import BaseModel


class Resource(models.TextChoices):
    """Admin panel bo'limlari (dizayndagi menyu bo'yicha)."""
    APPLICATIONS = "applications", "Arizalar"
    CANDIDATES = "candidates", "Talabalar (o'qish, progress, SMS, guruhni almashtirish, qo'shimcha urinish)"
    GROUPS = "groups", "Guruhlar"
    LIVE = "live", "Zoom darslar va qatnashuv"
    TASKS = "tasks", "Topshiriqlarni tekshirish"
    DISCUSSIONS = "discussions", "Muhokamalar (guruh chati)"
    COURSES = "courses", "Kurslar"
    CONTENT = "content", "Kontent: bo'limlar, darslar, testlar"
    PAYMENTS = "payments", "To'lovlar"
    STAFF = "staff", "Xodimlar, rollar, amallar jurnali"
    SETTINGS = "settings", "Sozlamalar"


class Action(models.TextChoices):
    VIEW = "view", "Ko'rish"
    CREATE = "create", "Yaratish"
    UPDATE = "update", "O'zgartirish"
    DELETE = "delete", "O'chirish"


class Role(BaseModel):
    name = models.CharField("nomi", max_length=64, unique=True)
    description = models.CharField("izoh", max_length=255, blank=True)
    locked = models.BooleanField(
        "super admin", default=False, editable=False,
        help_text="Hamma ruxsat va hamma guruh. O'zgartirilmaydi, o'chirilmaydi.",
    )

    class Meta:
        verbose_name = "rol"
        verbose_name_plural = "rollar"
        ordering = ("-locked", "name")

    def __str__(self):
        return self.name


class RolePermission(models.Model):
    role = models.ForeignKey(Role, verbose_name="rol", on_delete=models.CASCADE, related_name="permissions")
    resource = models.CharField("bo'lim", max_length=16, choices=Resource.choices)
    action = models.CharField("amal", max_length=8, choices=Action.choices)

    class Meta:
        verbose_name = "ruxsat"
        verbose_name_plural = "ruxsatlar"
        constraints = [models.UniqueConstraint(fields=["role", "resource", "action"], name="uniq_role_perm")]

    def __str__(self):
        return f"{self.get_resource_display()}: {self.get_action_display()}"

    @property
    def key(self):
        return f"{self.resource}.{self.action}"


class AuditLog(models.Model):
    """Admin API orqali qilingan har o'zgartirish. Faqat yoziladi — tahrirlanmaydi."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="kim", on_delete=models.SET_NULL,
                              null=True, related_name="+")
    action = models.CharField("amal", max_length=64)            # "application.approve"
    summary = models.CharField("tavsif", max_length=255)        # "Arizani tasdiqladi: ..."
    target_type = models.CharField("obyekt turi", max_length=32, blank=True)
    target_id = models.CharField("obyekt", max_length=64, blank=True)
    meta = models.JSONField("qo'shimcha", null=True, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    created_at = models.DateTimeField("vaqt", default=timezone.now, db_index=True)

    class Meta:
        verbose_name = "jurnal yozuvi"
        verbose_name_plural = "amallar jurnali"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["target_type", "target_id"])]

    def __str__(self):
        return self.summary


class EmailCode(models.Model):
    """Parol to'g'ri kiritilgach xodimning emailiga yuborilgan kirish kodi (2-bosqich). `id` — frontendga
    beriladigan sessionId. Kodning o'zi saqlanmaydi (faqat HMAC). `user` bo'sh — 2026-12-21 gacha yaratilgan
    (eski "faqat email kod" usuli), bunday kod qabul qilinmaydi.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, null=True, blank=True,
                             related_name="+", verbose_name="xodim")
    email = models.EmailField("email", db_index=True)
    code_hash = models.CharField(max_length=64, blank=True, editable=False)
    attempts = models.PositiveSmallIntegerField("noto'g'ri urinishlar", default=0)
    sent = models.BooleanField("xat ketdi", default=False)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    created_at = models.DateTimeField("yaratilgan", default=timezone.now, db_index=True)
    expires_at = models.DateTimeField("amal qiladi")
    used_at = models.DateTimeField("ishlatilgan", null=True, blank=True)

    class Meta:
        verbose_name = "email kod"
        verbose_name_plural = "email kodlar"
        ordering = ("-created_at",)

    def __str__(self):
        return self.email

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at
