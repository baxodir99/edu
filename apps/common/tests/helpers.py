"""Testlar uchun yordamchilar. Hamma ma'lumot to'qima — haqiqiy shaxs yo'q."""
import re

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import CitizenProfile, Kind, User
from apps.staff.roles import SUPER_ADMIN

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
                                    kind=Kind.CANDIDATE, **extra)
    CitizenProfile.objects.create(user=user, pinfl=pinfl, passport_series="AB",
                                  passport_number="1234567", last_name="SINOVOV",
                                  first_name="SINOV")
    return user


def make_staff(phone="998935556677", role=SUPER_ADMIN, password=PASSWORD, email=""):
    """`role` — rol nomi (SUPER_ADMIN, "Moderator"...), `staff.Role` yoki None (rolsiz xodim)."""
    from apps.staff.models import Role

    if isinstance(role, str):
        role = Role.objects.get(name=role)
    return User.objects.create_user(phone=phone, password=password, kind=Kind.STAFF, role=role, email=email,
                                    full_name="XODIM XODIMOV")


def make_mentor(phone="998935550001", email="", groups=()):
    """Rolsiz xodim; `groups` ga mentor qilib biriktiriladi (mentorlik — rol emas)."""
    user = make_staff(phone=phone, role=None, email=email)
    for group in groups:
        group.mentors.add(user)
    return user


def client_for(user):
    from apps.authentication.services.accounts import issue_tokens

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)['access']}")
    return client


class CacheClearMixin:
    def setUp(self):
        super().setUp()
        cache.clear()
