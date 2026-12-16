"""Xodimning admin panelga (`/api/admin/v1`) kirishi.

Qaror (foydalanuvchi, 2026-12-15): asosiy yo'l — email kiritadi → emailga kod → tasdiqlaydi.
Parol bilan kirish ham qoldi (telefon yoki email + parol), keyin o'zgarishi mumkin.
Sessiya: access 15 daqiqa, refresh 6 soat — 6 soatdan keyin qayta kiriladi (refresh muddatni
uzaytirmaydi). Tokenlarda `scope: "admin"`: talaba tokeni admin API'ga, admin tokeni talabaning
refresh'iga o'tmaydi.
"""
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.mail import send_mail
from django.db.models import F, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import status
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import Kind, User
from apps.authentication.services.accounts import blocked_error
from apps.common import limits
from apps.common.exceptions import ApiError

from ..models import EmailCode

logger = logging.getLogger(__name__)

SCOPE_CLAIM = "scope"
ADMIN_SCOPE = "admin"
CODE_LENGTH = 6
CODE_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 3
RESEND_AFTER = 60  # soniya
LOGIN_WINDOW = 15 * limits.MINUTE


# ================================================================ tokenlar

class StaffAccessToken(AccessToken):
    lifetime = timedelta(minutes=settings.ADMIN_ACCESS_MINUTES)


class StaffRefreshToken(RefreshToken):
    lifetime = timedelta(hours=settings.ADMIN_REFRESH_HOURS)
    access_token_class = StaffAccessToken


def _access(refresh):
    access = refresh.access_token
    access["exp"] = min(access["exp"], refresh["exp"])     # sessiyadan uzoq yashamasin
    return str(access)


def issue_tokens(user):
    refresh = StaffRefreshToken.for_user(user)
    refresh[SCOPE_CLAIM] = ADMIN_SCOPE
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    return {"access": _access(refresh), "refresh": str(refresh)}


def _session_over():
    return ApiError("token_not_valid", "Sessiya muddati tugagan. Qaytadan kiring.",
                    status_code=status.HTTP_401_UNAUTHORIZED)


def refresh(token):
    """Yangi access + yangi refresh. Refresh muddati UZAYMAYDI — sessiya kirgandan 6 soat."""
    try:
        old = StaffRefreshToken(token)
    except TokenError:
        raise _session_over() from None
    if old.get(SCOPE_CLAIM) != ADMIN_SCOPE:
        raise _session_over()
    user = User.objects.filter(pk=old.get("user_id"), kind=Kind.STAFF, is_active=True).first()
    if user is None:
        raise _session_over()
    exp = old["exp"]
    old.blacklist()
    old.set_jti()
    old.set_iat()
    old["exp"] = exp
    old.outstand()
    return {"access": _access(old), "refresh": str(old)}


def logout(token):
    try:
        StaffRefreshToken(token).blacklist()
    except TokenError:
        pass   # allaqachon yaroqsiz — natija baribir "chiqildi"


def is_admin_token(validated_token):
    return validated_token is not None and validated_token.get(SCOPE_CLAIM) == ADMIN_SCOPE


def reject_admin_refresh(token):
    """Talabaning `/auth/refresh` i admin tokenini yangilamasin (muddati 7 kunga cho'zilib ketadi)."""
    try:
        if RefreshToken(token).get(SCOPE_CLAIM) == ADMIN_SCOPE:
            raise InvalidToken()
    except TokenError:
        pass   # yaroqsiz token — simplejwt o'zi rad etadi


# ================================================================ email kod

def _hash(session_id, code):
    return salted_hmac("staff.email_code", f"{session_id}:{code}").hexdigest()


def _too_many(wait):
    return ApiError("too_many_attempts", "Kod juda ko'p so'raldi. Birozdan keyin urinib ko'ring.",
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS, retry_after=wait)


def _staff_by_email(email):
    return User.objects.filter(kind=Kind.STAFF, is_active=True, email__iexact=email).first()


def send_code(email, ip=None):
    """Email bazada bo'lmasa ham javob bir xil — xodim emaillari oshkor bo'lmasin."""
    email = email.strip().lower()
    scopes = [(f"email-code:{email}", ((limits.HOUR, 5), (limits.DAY, 10)))]
    if ip:
        scopes.append((f"email-code-ip:{ip}", ((limits.HOUR, 20),)))
    last = EmailCode.objects.filter(email=email, sent=True).order_by("-created_at").first()
    waits = [limits.wait(scopes)]
    if last:
        passed = (timezone.now() - last.created_at).total_seconds()
        if passed < RESEND_AFTER:
            waits.append(int(RESEND_AFTER - passed) + 1)
    waits = [w for w in waits if w]
    if waits:
        raise _too_many(max(waits))
    limits.hit(scopes)

    record = EmailCode(email=email, ip=ip or None, expires_at=timezone.now() + CODE_TTL)
    if _staff_by_email(email):
        code = settings.VERIFICATION_TEST_CODE or f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"
        record.code_hash = _hash(record.id, code)
        minutes = int(CODE_TTL.total_seconds() // 60)
        try:
            send_mail(
                "Admin panelga kirish kodi",
                f"Kirish kodi: {code}\n\nKod {minutes} daqiqa amal qiladi. Hech kimga aytmang.\n"
                "Agar kirishni siz so'ramagan bo'lsangiz, xatni e'tiborsiz qoldiring.",
                None, [email],
            )
        except Exception as exc:   # noqa: BLE001 — pochta xizmati xatosining turi har xil
            logger.warning("Kirish kodi yuborilmadi | %s", type(exc).__name__)   # matnida kalit bo'lishi mumkin
            record.save()
            raise ApiError("service_unavailable", "Xat yuborib bo'lmadi. Birozdan keyin urinib ko'ring.",
                           status_code=status.HTTP_503_SERVICE_UNAVAILABLE) from None
        record.sent = True
    record.save()
    return record


def _invalid(remaining):
    message = "Kod noto'g'ri yoki muddati tugagan."
    return ApiError("invalid_code", message, fields={"code": [message]}, attempts_left=remaining)


def verify_code(session_id, email, code):
    """To'g'ri bo'lsa — xodim (kod bir marta ishlatiladi), aks holda ApiError."""
    email = email.strip().lower()
    record = EmailCode.objects.filter(id=session_id, email=email, used_at__isnull=True).first()
    if record is None or record.is_expired:
        raise _invalid(0)
    counted = EmailCode.objects.filter(pk=record.pk, used_at__isnull=True,
                                       attempts__lt=MAX_ATTEMPTS).update(attempts=F("attempts") + 1)
    if not counted:
        raise _invalid(0)
    if not record.code_hash or not constant_time_compare(record.code_hash, _hash(record.id, str(code))):
        raise _invalid(max(MAX_ATTEMPTS - record.attempts - 1, 0))
    if not EmailCode.objects.filter(pk=record.pk, used_at__isnull=True).update(used_at=timezone.now()):
        raise _invalid(0)
    user = _staff_by_email(email)
    if user is None:          # kod yuborilgandan keyin bloklangan
        raise _invalid(0)
    return user


# ================================================================ parol

def password_login(login, password, ip=None):
    """`login` — telefon (998XXXXXXXXX) yoki email."""
    login = login.strip().lower()
    scopes = [(f"admin-login:{login}", ((LOGIN_WINDOW, 5),))]
    if ip:
        scopes.append((f"admin-login-ip:{ip}", ((LOGIN_WINDOW, 30),)))
    wait = limits.wait(scopes)
    if wait:
        raise ApiError("too_many_attempts", "Noto'g'ri urinishlar ko'p bo'ldi. Birozdan keyin urinib ko'ring.",
                       status_code=status.HTTP_429_TOO_MANY_REQUESTS, retry_after=wait)
    found = User.objects.filter(Q(phone=login) | Q(email__iexact=login), kind=Kind.STAFF).first() if login else None
    user = authenticate(phone=found.phone, password=password) if found else None
    if user is None and (error := blocked_error(found, password)):
        raise error
    if user is None or user.kind != Kind.STAFF:
        limits.hit(scopes)
        raise ApiError("invalid_credentials", "Login yoki parol noto'g'ri.")
    limits.reset(scopes[:1])
    return user
