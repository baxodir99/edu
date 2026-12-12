"""SMS kod: 6 raqam, 3 daqiqa, bir marta, 5 ta noto'g'ri urinish.

Registration'dagi `apps/users/services/sms_code.py` mantiqi asosida.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import status

from apps.accounts.models import Role, User
from apps.common import limits
from apps.common.exceptions import ApiError
from apps.integrations import sms
from apps.integrations.base import IntegrationError

from ..models import CodePurpose, PhoneCode

CODE_LENGTH = 6
CODE_TTL = timedelta(minutes=3)
MAX_ATTEMPTS = 5
RESEND_AFTER = 60  # soniya


def _hash(session_id, code):
    return salted_hmac("authentication.phone_code", f"{session_id}:{code}").hexdigest()


def _scopes(phone, ip):
    scopes = [(f"sms:{phone}", ((limits.HOUR, 5), (limits.DAY, 10)))]
    if ip:
        scopes.append((f"sms-ip:{ip}", ((limits.HOUR, 20),)))
    return scopes


def _resend_wait(phone):
    last = PhoneCode.objects.filter(phone=phone, sent=True).order_by("-created_at").first()
    if last is None:
        return None
    passed = (timezone.now() - last.created_at).total_seconds()
    return int(RESEND_AFTER - passed) + 1 if passed < RESEND_AFTER else None


def _too_many(wait):
    return ApiError(
        "too_many_attempts",
        "Kod juda ko'p so'raldi. Birozdan keyin urinib ko'ring.",
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        retry_after=wait,
    )


def _should_send(phone, purpose):
    """Parol faqat mavjud faol nomzodga tiklanadi; javob esa bir xil bo'ladi."""
    if purpose == CodePurpose.RESET_PASSWORD:
        return User.objects.filter(phone=phone, is_active=True, role=Role.CANDIDATE).exists()
    return True


def send_code(phone, purpose, ip=None):
    if purpose == CodePurpose.REGISTER and User.objects.filter(phone=phone).exists():
        raise ApiError(
            "phone_taken",
            "Bu raqam bilan akkaunt bor. Tizimga kiring yoki parolni tiklang.",
            status_code=status.HTTP_409_CONFLICT,
            fields={"phone": ["Raqam band."]},
        )

    scopes = _scopes(phone, ip)
    waits = [w for w in (_resend_wait(phone), limits.wait(scopes)) if w]
    if waits:
        raise _too_many(max(waits))
    limits.hit(scopes)

    record = PhoneCode(phone=phone, purpose=purpose, ip=ip or None,
                       expires_at=timezone.now() + CODE_TTL)
    if _should_send(phone, purpose):
        code = settings.VERIFICATION_TEST_CODE or f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"
        record.code_hash = _hash(record.id, code)
        try:
            sms.send(phone, f"Tasdiqlash kodi: {code}. Hech kimga aytmang.")
        except IntegrationError:
            record.save()
            raise ApiError(
                "service_unavailable",
                "SMS yuborib bo'lmadi. Birozdan keyin urinib ko'ring.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from None
        record.sent = True
    record.save()
    return record


def _invalid(remaining):
    message = "Kod noto'g'ri yoki muddati tugagan."
    return ApiError(
        "invalid_code",
        message,
        fields={"sms_code": [message]},
        attempts_left=remaining,
    )


def verify(session_id, phone, purpose, code):
    """Kod to'g'ri bo'lsa yozuvni "ishlatilgan" qiladi, aks holda ApiError."""
    record = PhoneCode.objects.filter(
        id=session_id, phone=phone, purpose=purpose, used_at__isnull=True
    ).first()
    if record is None or record.is_expired:
        raise _invalid(0)

    # Hisoblagich avval oshiriladi — parallel so'rovlar limitdan o'tib ketmasin
    counted = PhoneCode.objects.filter(
        pk=record.pk, used_at__isnull=True, attempts__lt=MAX_ATTEMPTS
    ).update(attempts=F("attempts") + 1)
    if not counted:
        raise _invalid(0)

    if not record.code_hash or not constant_time_compare(record.code_hash, _hash(record.id, str(code))):
        raise _invalid(max(MAX_ATTEMPTS - record.attempts - 1, 0))

    # Bir marta: ikki parallel so'rovdan faqat bittasi egallaydi
    claimed = PhoneCode.objects.filter(pk=record.pk, used_at__isnull=True).update(used_at=timezone.now())
    if not claimed:
        raise _invalid(0)
    return record
