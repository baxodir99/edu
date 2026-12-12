"""`seed_demo` uchun: guruhlar, to'qima nomzodlar, turli holatdagi arizalar."""
from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import CitizenProfile, Role, User
from apps.courses.models import CourseAccess
from apps.learning.models import Enrollment

from .models import Application, ApplicationStatus, CourseGroup

CANDIDATE_PASSWORD = "Sinov#2026"
CANDIDATE_PREFIX = "99890100000"
CANDIDATES = [
    ("TOSHMATOVA", "NILUFAR", "BAXTIYOROVNA"),
    ("QODIROV", "SARDOR", "OLIMOVICH"),
    ("ERGASHEVA", "MOHINUR", "RUSTAMOVNA"),
    ("YUSUPOV", "DONIYOR", "AKMALOVICH"),
    ("SAIDOVA", "ZARINA", "FURQATOVNA"),
    ("NORMATOV", "ULUG'BEK", "SHAVKATOVICH"),
]


def clear():
    from apps.payments.models import Invoice

    Invoice.objects.all().delete()
    Application.objects.all().delete()
    Enrollment.objects.all().delete()
    CourseGroup.objects.all().delete()
    User.objects.filter(phone__startswith=CANDIDATE_PREFIX, role=Role.CANDIDATE).delete()


def _candidate(index, names):
    last, first, middle = names
    user = User.objects.create_user(
        phone=f"{CANDIDATE_PREFIX}{index}", password=CANDIDATE_PASSWORD, role=Role.CANDIDATE,
        full_name=f"{last} {first} {middle}", email=f"nomzod{index}@example.uz",
    )
    CitizenProfile.objects.create(user=user, pinfl=f"3010199000{index:04d}", passport_series="AA",
                                  passport_number=f"{1000000 + index}", last_name=last, first_name=first,
                                  middle_name=middle)
    return user


def seed(courses, admin=None):
    """courses — seed_demo yaratgan kurslar. Qaytaradi: (guruhlar, nomzodlar)."""
    now = timezone.now()
    today = now.date()
    paid = [c for c in courses if c.access == CourseAccess.GROUP]
    free = [c for c in courses if c.access == CourseAccess.OPEN]
    groups = []
    for offset, course in enumerate(paid):
        short = course.category
        groups.append(CourseGroup.objects.create(
            course=course, title=f"{short} — 1-oqim", starts_on=today + timedelta(days=20 + offset * 10),
            ends_on=today + timedelta(days=80 + offset * 10), capacity=200, price=1_200_000 + offset * 300_000,
            admission_opens_at=now - timedelta(days=3), admission_closes_at=now + timedelta(days=14),
            is_published=True,
        ))
        groups.append(CourseGroup.objects.create(
            course=course, title=f"{short} — 2-oqim", starts_on=today + timedelta(days=100),
            ends_on=today + timedelta(days=160), capacity=150, price=1_200_000 + offset * 300_000,
            admission_opens_at=now + timedelta(days=40), admission_closes_at=now + timedelta(days=90),
            is_published=True,
        ))

    users = [_candidate(i, names) for i, names in enumerate(CANDIDATES, start=1)]
    first = groups[0]
    second = groups[2] if len(groups) > 2 else first
    for user in (users[0], users[2]):
        Application.objects.create(candidate=user, group=first)
    # tasdiqlangan: invoice ochiladi (mock); bittasi to'langan — guruhga yozilgan
    from apps.admissions.services.applications import approve
    from apps.payments.services.invoices import mark_paid

    approve(Application.objects.create(candidate=users[3], group=first), admin)
    paid = approve(Application.objects.create(candidate=users[1], group=second), admin)
    mark_paid(paid.invoices.get(), "demo")
    Application.objects.create(candidate=users[4], group=second, status=ApplicationStatus.REJECTED,
                               reject_reason="Til sertifikati ilova qilinmagan. Qayta topshirishingiz mumkin.",
                               reviewed_by=admin, reviewed_at=now)
    Application.objects.create(candidate=users[5], group=second)
    for course in free:
        Enrollment.objects.create(user=users[0], course=course)
    return groups, users
