"""Sertifikat (10a): admin guruh ro'yxatida "beriladi" belgilaganda yaratiladi.

Raqamlash registration mantig'i bo'yicha: sertifikat raqami ("MO 100001") tarix bo'yicha davom etadi, qayd raqami —
yil bo'yicha. Edu raqamlari registration bilan to'qnashmasligi uchun alohida oraliqdan (Sozlamalar). Ma'lumotlar
(F.I.Sh., kurs, soat, sanalar) berilgan paytdagidek saqlanadi — keyin kurs nomi o'zgarsa ham sertifikat o'zgarmaydi.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel
from apps.common.storage import get_private_storage


class Certificate(BaseModel):
    enrollment = models.ForeignKey("learning.Enrollment", verbose_name="o'qish", on_delete=models.PROTECT,
                                   related_name="certificates")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="talaba", on_delete=models.PROTECT,
                             related_name="certificates")
    course = models.ForeignKey("courses.Course", verbose_name="kurs", on_delete=models.PROTECT,
                               related_name="certificates")
    group = models.ForeignKey("admissions.CourseGroup", verbose_name="guruh", on_delete=models.PROTECT,
                              related_name="certificates")
    number = models.PositiveBigIntegerField("sertifikat raqami", unique=True)
    register_year = models.PositiveSmallIntegerField("qayd yili")
    register_number = models.PositiveIntegerField("qayd raqami")
    code = models.CharField("tekshirish kodi", max_length=32, unique=True, editable=False,
                            help_text="QR kodda — tasodifiy, taxmin qilib bo'lmaydi.")
    last_name = models.CharField("familiya", max_length=100)
    first_name = models.CharField("ism", max_length=100)
    middle_name = models.CharField("otasining ismi", max_length=100, blank=True)
    pinfl = models.CharField("JShShIR", max_length=14, blank=True)
    course_title = models.CharField("kurs nomi", max_length=255)
    hours = models.PositiveSmallIntegerField("soat", default=0)
    starts_on = models.DateField("boshlangan")
    ends_on = models.DateField("tugagan")
    issued_on = models.DateField("berilgan sana")
    pdf = models.FileField("PDF", upload_to="certificates/%Y/", storage=get_private_storage, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="berdi", null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField("bekor qilingan", null=True, blank=True)
    revoked_reason = models.CharField("bekor qilish sababi", max_length=255, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="bekor qildi", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "sertifikat"
        verbose_name_plural = "sertifikatlar"
        ordering = ("-number",)
        constraints = [
            models.UniqueConstraint(fields=["register_year", "register_number"], name="unique_register_number"),
            models.UniqueConstraint(fields=["enrollment"], condition=Q(revoked_at__isnull=True),
                                    name="one_valid_certificate_per_enrollment"),
        ]

    def __str__(self):
        return f"{self.display_number} — {self.full_name}"

    @property
    def display_number(self):
        return f"MO {self.number:05d}"

    @property
    def full_name(self):
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)

    @property
    def is_valid(self):
        return self.revoked_at is None
