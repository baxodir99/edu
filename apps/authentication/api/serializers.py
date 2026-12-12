import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.serializers import UserSerializer

from ..models import CodePurpose

PASSPORT_RE = re.compile(r"^[A-Z]{2}\d{7}$")


class PhoneField(serializers.CharField):
    """998XXXXXXXXX; ortiqcha belgilar (+, bo'sh joy, qavslar) olib tashlanadi."""

    def to_internal_value(self, data):
        digits = re.sub(r"\D", "", super().to_internal_value(data))
        if len(digits) == 9:
            digits = "998" + digits
        if not re.fullmatch(r"998\d{9}", digits):
            raise serializers.ValidationError("Telefon raqamini to'liq kiriting.")
        return digits


class PinflField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data).strip()
        if not re.fullmatch(r"\d{14}", value):
            raise serializers.ValidationError("JShShIR 14 ta raqamdan iborat.")
        return value


class PassportField(serializers.CharField):
    """"AA 1234567" va "aa1234567" → "AA1234567"."""

    def to_internal_value(self, data):
        value = re.sub(r"\s", "", super().to_internal_value(data)).upper()
        if not PASSPORT_RE.fullmatch(value):
            raise serializers.ValidationError("Pasport: 2 ta harf va 7 ta raqam, masalan AA1234567.")
        return value


def _check_password(value):
    try:
        validate_password(value)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages)) from None
    return value


class CaptchaMixin(serializers.Serializer):
    captcha_id = serializers.CharField()
    captcha_answer = serializers.CharField()


class CaptchaSerializer(serializers.Serializer):
    captcha_id = serializers.CharField()
    question = serializers.CharField()


class CitizenLookupSerializer(serializers.Serializer):
    pinfl = PinflField()
    passport = PassportField()


class CitizenSerializer(serializers.Serializer):
    name = serializers.CharField()
    address = serializers.CharField(allow_null=True)


class SmsSendSerializer(CaptchaMixin):
    phone = PhoneField()
    purpose = serializers.ChoiceField(choices=CodePurpose.choices)


class SmsSentSerializer(serializers.Serializer):
    sms_session_id = serializers.UUIDField()
    expires_in = serializers.IntegerField()
    retry_after = serializers.IntegerField()


class RegisterSerializer(serializers.Serializer):
    pinfl = PinflField()
    passport = PassportField()
    phone = PhoneField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    sms_session_id = serializers.UUIDField()
    sms_code = serializers.CharField(max_length=10)

    def validate_password(self, value):
        return _check_password(value)


class LoginSerializer(CaptchaMixin):
    phone = PhoneField()
    password = serializers.CharField(trim_whitespace=False)


class AuthResultSerializer(serializers.Serializer):
    user = UserSerializer()
    access = serializers.CharField()
    refresh = serializers.CharField()


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class PasswordResetSerializer(serializers.Serializer):
    phone = PhoneField()
    sms_session_id = serializers.UUIDField()
    sms_code = serializers.CharField(max_length=10)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_new_password(self, value):
        return _check_password(value)
