"""Testlar uchun yordamchilar. Hamma ma'lumot to'qima — haqiqiy shaxs yo'q."""
import re

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import CitizenProfile, Role, User

PASSWORD = "Sinov#2026"
PINFL = "30101900000017"
PASSPORT = "AB1234567"
PHONE = "998901112233"


def solve(question):
    left, right = map(int, re.findall(r"\d+", question))
    return str(left + right)


def captcha(client):
    body = client.get("/api/v1/auth/captcha").json()
    return {"captchaId": body["captchaId"], "captchaAnswer": solve(body["question"])}


def make_candidate(phone=PHONE, pinfl=PINFL, password=PASSWORD, **extra):
    user = User.objects.create_user(phone=phone, password=password, full_name="SINOVOV SINOV",
                                    role=Role.CANDIDATE, **extra)
    CitizenProfile.objects.create(user=user, pinfl=pinfl, passport_series="AB",
                                  passport_number="1234567", last_name="SINOVOV",
                                  first_name="SINOV")
    return user


def make_staff(phone="998935556677", role=Role.ADMIN, password=PASSWORD):
    return User.objects.create_user(phone=phone, password=password, role=role,
                                    full_name="XODIM XODIMOV")


def client_for(user):
    from apps.authentication.services.accounts import issue_tokens

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)['access']}")
    return client


class CacheClearMixin:
    def setUp(self):
        super().setUp()
        cache.clear()
