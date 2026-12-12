"""Arifmetik CAPTCHA, serverda tekshiriladi.

captchaId — imzolangan token: ichida faqat bir martalik nonce va javobning
HMAC i bor (javobning o'zi yo'q). 5 daqiqa amal qiladi, bir marta ishlatiladi —
javob noto'g'ri bo'lsa ham.
"""
import secrets
import uuid

from django.core import signing
from django.core.cache import cache
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.common.exceptions import ApiError

SALT = "authentication.captcha"
TTL = 5 * 60


def _digest(nonce, answer):
    return salted_hmac(SALT, f"{nonce}:{answer}").hexdigest()


def issue():
    """(captcha_id, savol)."""
    left = secrets.randbelow(15) + 5
    right = secrets.randbelow(9) + 1
    nonce = uuid.uuid4().hex
    token = signing.dumps({"n": nonce, "h": _digest(nonce, left + right)}, salt=SALT)
    return token, f"{left} + {right} ="


def is_valid(captcha_id, answer):
    try:
        data = signing.loads(captcha_id or "", salt=SALT, max_age=TTL)
    except signing.BadSignature:
        return False
    # Bir marta: ikkinchi urinishda kesh kaliti allaqachon bor
    if not cache.add(f"captcha:used:{data['n']}", 1, timeout=TTL):
        return False
    answer = str(answer or "").strip()
    if not answer.isdigit():
        return False
    return constant_time_compare(data["h"], _digest(data["n"], int(answer)))


def require(captcha_id, answer):
    if not is_valid(captcha_id, answer):
        raise ApiError(
            "invalid_captcha",
            "Tekshiruv savoliga javob noto'g'ri. Yangi savolga javob bering.",
            fields={"captcha_answer": ["Javob noto'g'ri."]},
        )
