"""Admin panel yuklagan fayllar (spets 4.6 `Media`, S3'siz).

Oqim: `POST /uploads` (multipart) → `Media` → material saqlanganda `mediaId` bilan biriktiriladi
(`services.attach`): material maydoni shu faylning o'ziga ishora qiladi (nusxa olinmaydi),
`attached=True`. Biriktirilmagan va 24 soatdan eski fayllarni `cleanup_uploads` o'chiradi.
S3 keyin ulanganda (11-bosqich) `presign`/`complete` shu modelga qo'shiladi.
"""
from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class MediaKind(models.TextChoices):
    PDF = "pdf", "PDF"
    IMAGE = "image", "Rasm"
    VIDEO = "video", "Video"
    AUDIO = "audio", "Audio"
    FILE = "file", "Fayl (yuklab olish)"


class Media(BaseModel):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="yuklagan", on_delete=models.PROTECT,
                              related_name="+")
    kind = models.CharField("turi", max_length=5, choices=MediaKind.choices)
    file = models.FileField("fayl", upload_to="uploads/%Y/%m/")
    file_name = models.CharField("asl nomi", max_length=255)
    size = models.PositiveBigIntegerField("hajmi (bayt)")
    page_count = models.PositiveIntegerField("sahifalar", null=True, blank=True)
    width = models.PositiveIntegerField("eni", null=True, blank=True)
    height = models.PositiveIntegerField("bo'yi", null=True, blank=True)
    attached = models.BooleanField("biriktirilgan", default=False, db_index=True,
                                   help_text="Biriktirilmagan fayl 24 soatdan keyin o'chiriladi.")

    class Meta:
        verbose_name = "yuklangan fayl"
        verbose_name_plural = "yuklangan fayllar"
        ordering = ("-created_at",)

    def __str__(self):
        return self.file_name
