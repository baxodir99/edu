import uuid

from django.db import models


class BaseModel(models.Model):
    """Biznes obyektlari uchun: UUID kalit va yaratilgan/o'zgargan vaqt."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField("yaratilgan", auto_now_add=True)
    updated_at = models.DateTimeField("o'zgargan", auto_now=True)

    class Meta:
        abstract = True
