"""Ro'yxatdan o'tish, kirish, parolni tiklash, tokenlar."""
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import CitizenProfile, Kind, User
from apps.common import limits
from apps.common.exceptions import ApiError

from ..models import CodePurpose
from . import citizen as citizen_service
from . import phone_codes

LOGIN_WINDOW = 15 * limits.MINUTE


def issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    user.last_login = timezone.now()                    # admin panel "Oxirgi kirish"
    user.save(update_fields=["last_login"])
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def revoke_all_tokens(user):
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def _phone_taken():
    return ApiError(
        "phone_taken",
        "Bu raqam bilan akkaunt bor. Tizimga kiring yoki parolni tiklang.",
        status_code=status.HTTP_409_CONFLICT,
        fields={"phone": ["Raqam band."]},
    )


def register(*, pinfl, passport, phone, email, password, sms_session_id, sms_code, ip=None):
    if User.objects.filter(phone=phone).exists():
        raise _phone_taken()
    person = citizen_service.lookup(pinfl, passport, ip=ip)
    phone_codes.verify(sms_session_id, phone, CodePurpose.REGISTER, sms_code)

    try:
        with transaction.atomic():
            user = User(phone=phone, email=email, full_name=person.full_name, kind=Kind.CANDIDATE)
            user.set_password(password)
            user.save()
            CitizenProfile.objects.create(
                user=user,
                pinfl=person.pinfl,
                passport_series=person.passport_series,
                passport_number=person.passport_number,
                last_name=person.last_name,
                first_name=person.first_name,
                middle_name=person.middle_name,
                birth_date=person.birth_date,
                sex=person.sex,
                birth_place=person.birth_place,
                passport_issued_by=person.passport_issued_by,
                passport_expires=person.passport_expires,
            )
    except IntegrityError:
        # Parallel so'rov shu orada raqam yoki JShShIR ni egallab oldi
        citizen_service.ensure_not_registered(pinfl)
        raise _phone_taken() from None
    return user


def _login_scopes(phone, ip):
    scopes = [(f"login:{phone}", ((LOGIN_WINDOW, 5),))]
    if ip:
        scopes.append((f"login-ip:{ip}", ((LOGIN_WINDOW, 30),)))
    return scopes


def blocked_error(user, password):
    """Bloklangan akkaunt: faqat parol to'g'ri bo'lsa aytiladi (aks holda oddiy "noto'g'ri")."""
    if user is not None and not user.is_active and user.blocked_at and user.check_password(password):
        return ApiError("account_blocked", "Akkauntingiz bloklangan. Ma'muriyatga murojaat qiling.",
                        status_code=status.HTTP_403_FORBIDDEN)
    return None


def login(*, phone, password, ip=None):
    scopes = _login_scopes(phone, ip)
    wait = limits.wait(scopes)
    if wait:
        raise ApiError(
            "too_many_attempts",
            "Noto'g'ri urinishlar ko'p bo'ldi. Birozdan keyin qayta urinib ko'ring.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            retry_after=wait,
        )

    user = authenticate(phone=phone, password=password)
    # Xodimlar talaba kabinetiga kirmaydi — ular /admin/ dan foydalanadi
    if user is None and (error := blocked_error(User.objects.filter(phone=phone, kind=Kind.CANDIDATE).first(),
                                                password)):
        raise error
    if user is None or user.kind != Kind.CANDIDATE:
        limits.hit(scopes)
        raise ApiError("invalid_credentials", "Telefon raqami yoki parol noto'g'ri.")

    limits.reset(scopes[:1])
    return user


def reset_password(*, phone, sms_session_id, sms_code, new_password):
    phone_codes.verify(sms_session_id, phone, CodePurpose.RESET_PASSWORD, sms_code)
    user = User.objects.filter(phone=phone, is_active=True, kind=Kind.CANDIDATE).first()
    if user is None:  # kod bunday raqamga umuman yuborilmagan bo'ladi
        raise ApiError("invalid_code", "Kod noto'g'ri yoki muddati tugagan.")
    user.set_password(new_password)
    user.save(update_fields=["password"])
    revoke_all_tokens(user)
    return user
