"""Sozlamalarni o'qish (keshda, 60 s) va saqlash."""
from django.core.cache import cache

from ..models import SiteConfig

KEY = "siteconfig:v1"
FIELDS = [f.name for f in SiteConfig._meta.fields if f.name not in ("id", "updated_at")]
CERTIFICATE_FIELDS = [name for name in FIELDS if name.startswith("certificate_")]
LEARNING_FIELDS = [name for name in FIELDS if name not in CERTIFICATE_FIELDS]


def get():
    config = cache.get(KEY)
    if config is None:
        config, _ = SiteConfig.objects.get_or_create(pk=1)
        cache.set(KEY, config, 60)
    return config


def save(data):
    config, _ = SiteConfig.objects.get_or_create(pk=1)
    for name in FIELDS:
        if name in data:
            setattr(config, name, data[name])
    config.full_clean()
    config.save()
    cache.delete(KEY)
    return config
