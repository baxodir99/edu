"""IIV dan shaxsni aniqlash — ro'yxatdan o'tish uchun.

Natija 30 daqiqa keshlanadi: "IIV dan yuklash" va keyingi "Ro'yxatdan o'tish"
IIV ga ikki marta bormasin.
"""
import hashlib

from django.core.cache import cache
from rest_framework import status

from apps.accounts.models import CitizenProfile
from apps.common import limits
from apps.common.exceptions import ApiError
from apps.integrations import iiv
from apps.integrations.base import IntegrationError

CACHE_TTL = 30 * 60


def _cache_key(pinfl, passport):
    return "iiv:" + hashlib.sha256(f"{pinfl}:{passport}".encode()).hexdigest()


def ensure_not_registered(pinfl):
    if CitizenProfile.objects.filter(pinfl=pinfl).exists():
        raise ApiError(
            "already_registered",
            "Bu JShShIR bilan akkaunt ochilgan. Tizimga kiring.",
            status_code=status.HTTP_409_CONFLICT,
            fields={"pinfl": ["Akkaunt mavjud."]},
        )


def lookup(pinfl, passport, ip=None):
    """iiv.Citizen qaytaradi yoki ApiError."""
    ensure_not_registered(pinfl)

    key = _cache_key(pinfl, passport)
    cached = cache.get(key)
    if cached is not None:
        return cached

    if ip:
        scopes = [(f"iiv-ip:{ip}", ((limits.HOUR, 10), (limits.DAY, 30)))]
        wait = limits.wait(scopes)
        if wait:
            raise ApiError(
                "throttled",
                "Juda ko'p so'rov. Birozdan keyin urinib ko'ring.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                retry_after=wait,
            )
        limits.hit(scopes)

    try:
        citizen = iiv.lookup(pinfl, passport)
    except iiv.CitizenNotFound:
        message = "JShShIR va pasport ma'lumotlari mos kelmadi. Tekshirib qayta kiriting."
        raise ApiError("citizen_not_found", message,
                       fields={"pinfl": [message], "passport": [message]}) from None
    except IntegrationError:
        raise ApiError(
            "service_unavailable",
            "IIV bazasi hozir javob bermayapti. Birozdan keyin urinib ko'ring.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from None

    cache.set(key, citizen, CACHE_TTL)
    return citizen
