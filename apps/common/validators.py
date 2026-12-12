from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.utils.deconstruct import deconstructible

DOCUMENT_EXTENSIONS = ["pdf", "jpg", "jpeg", "png"]
document_extension = FileExtensionValidator(DOCUMENT_EXTENSIONS)


@deconstructible
class MaxFileSize:
    """Fayl hajmi `UPLOAD_MAX_MB` dan oshmasin."""

    def __call__(self, file):
        limit = settings.UPLOAD_MAX_MB
        if file and file.size > limit * 1024 * 1024:
            raise ValidationError(f"Fayl hajmi {limit} MB dan oshmasligi kerak.", code="file_too_large")

    def __eq__(self, other):
        return isinstance(other, MaxFileSize)


max_file_size = MaxFileSize()
