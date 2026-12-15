"""Fayl yuklash va materialga biriktirish.

Tekshiruv: kengaytma + hajm (spets 10-bo'lim) va mazmun — rasm Pillow bilan ochiladi, PDF sahifalari
sanaladi (buzilgan fayl qabul qilinmaydi). Video/audio davomiyligi o'lchanmaydi (ffprobe yo'q) — admin
o'zi kiritadi.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.courses.models import (
    AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, PDF_EXTENSIONS, TASK_FILE_EXTENSIONS, VIDEO_EXTENSIONS, count_pdf_pages,
)

from ..models import Media, MediaKind

MB = 1024 * 1024
RULES = {
    MediaKind.PDF: (PDF_EXTENSIONS, 50),
    MediaKind.IMAGE: (IMAGE_EXTENSIONS, 10),
    MediaKind.VIDEO: (VIDEO_EXTENSIONS, 500),
    MediaKind.AUDIO: (AUDIO_EXTENSIONS, 50),
    MediaKind.FILE: (TASK_FILE_EXTENSIONS, 100),
}
ORPHAN_AFTER = timedelta(hours=24)


def _invalid(message, field="file"):
    return ApiError("validation_error", message, status_code=status.HTTP_400_BAD_REQUEST, fields={field: [message]})


def _extension(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def store(upload, kind, owner):
    """Faylni tekshirib saqlaydi va `Media` qaytaradi."""
    if kind not in RULES:
        raise _invalid(f"Turi: {', '.join(RULES)}.", "kind")
    extensions, limit_mb = RULES[kind]
    if _extension(upload.name) not in extensions:
        raise _invalid(f"Ruxsat etilgan: {', '.join(extensions)}.")
    if upload.size > limit_mb * MB:
        raise _invalid(f"Fayl {limit_mb} MB dan katta bo'lmasin.")
    media = Media(owner=owner, kind=kind, file_name=upload.name[:255], size=upload.size)
    if kind == MediaKind.PDF:
        try:
            media.page_count = count_pdf_pages(upload)
        except Exception:  # noqa: BLE001 — buzilgan / shifrlangan PDF
            raise _invalid("PDF o'qilmadi — fayl buzilgan yoki parol bilan himoyalangan.") from None
    elif kind == MediaKind.IMAGE:
        from PIL import Image, UnidentifiedImageError

        try:
            upload.seek(0)
            with Image.open(upload) as image:
                media.width, media.height = image.size
                image.verify()
        except (UnidentifiedImageError, OSError, SyntaxError):
            raise _invalid("Rasm o'qilmadi.") from None
        finally:
            upload.seek(0)
    media.file.save(upload.name, upload, save=False)
    media.save()
    return media


def resolve(media_id, kinds, field="mediaId"):
    """`mediaId` → `Media` (shu turdagi). Topilmasa yoki turi boshqa — 400."""
    media = Media.objects.filter(pk=media_id).first() if media_id else None
    if media is None:
        raise _invalid("Fayl topilmadi — avval yuklang.", field)
    if media.kind not in kinds:
        raise _invalid(f"Bu yerga {'/'.join(kinds)} fayl kerak.", field)
    return media


def attach(media, target, field_name):
    """`target.<field_name>` shu faylga ishora qiladi (nusxasiz). `target` ni chaqiruvchi saqlaydi."""
    getattr(target, field_name).name = media.file.name
    if not media.attached:
        media.attached = True
        media.save(update_fields=["attached", "updated_at"])


def orphans(now=None):
    return Media.objects.filter(attached=False, created_at__lt=(now or timezone.now()) - ORPHAN_AFTER)


def cleanup(now=None):
    """Biriktirilmagan eski fayllarni (diskdan ham) o'chiradi. Nechta o'chgani qaytadi."""
    count = 0
    for media in orphans(now):
        media.file.delete(save=False)
        media.delete()
        count += 1
    return count
