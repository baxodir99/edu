"""`seed_demo` uchun: guruhlar, to'qima talabalar, turli holatdagi arizalar."""
from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import CitizenProfile, Kind, User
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
    from apps.certificates import demo as certificates_demo
    from apps.payments.models import Invoice

    certificates_demo.clear()
    Invoice.objects.all().delete()
    Application.objects.all().delete()
    Enrollment.objects.all().delete()
    CourseGroup.objects.all().delete()
    User.objects.filter(phone__startswith=CANDIDATE_PREFIX, kind=Kind.CANDIDATE).delete()


def _candidate(index, names):
    last, first, middle = names
    user = User.objects.create_user(
        phone=f"{CANDIDATE_PREFIX}{index}", password=CANDIDATE_PASSWORD, kind=Kind.CANDIDATE,
        full_name=f"{last} {first} {middle}", email=f"talaba{index}@example.uz",
    )
    CitizenProfile.objects.create(user=user, pinfl=f"3010199000{index:04d}", passport_series="AA",
                                  passport_number=f"{1000000 + index}", last_name=last, first_name=first,
                                  middle_name=middle)
    return user


def seed(courses, admin=None):
    """courses — seed_demo yaratgan kurslar. Qaytaradi: (guruhlar, talabalar)."""
    now = timezone.now()
    today = now.date()
    paid = [c for c in courses if c.access == CourseAccess.GROUP]
    free = [c for c in courses if c.access == CourseAccess.OPEN]
    groups = []
    for offset, course in enumerate(paid):
        short = course.category
        groups.append(CourseGroup.objects.create(
            course=course, title=f"{short} — 1-oqim", starts_on=today + timedelta(days=20 + offset * 10),
            ends_on=today + timedelta(days=80 + offset * 10), capacity=200,
            admission_opens_at=now - timedelta(days=3), admission_closes_at=now + timedelta(days=14),
            is_published=True,
        ))
        groups.append(CourseGroup.objects.create(
            course=course, title=f"{short} — 2-oqim", starts_on=today + timedelta(days=100),
            ends_on=today + timedelta(days=160), capacity=150,
            admission_opens_at=now + timedelta(days=40), admission_closes_at=now + timedelta(days=90),
            is_published=True,
        ))

    # davom etayotgan guruh: 2 hafta oldin boshlangan, joy to'lgan — "joy ochilishi" va jonli darslarni ko'rish uchun
    running = CourseGroup.objects.create(
        course=paid[0], title=f"{paid[0].category} — 0-oqim (davom etmoqda)",
        starts_on=today - timedelta(days=14), ends_on=today + timedelta(days=46), capacity=1,
        admission_opens_at=now - timedelta(days=40), admission_closes_at=now - timedelta(days=16),
        is_published=True,
    )
    groups.append(running)
    for group in groups:
        if group.course.mentor.user_id:
            group.mentors.add(group.course.mentor.user_id)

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

    # davom etayotgan guruh: biri to'lagan, ikkinchisi "joy to'ldi" bilan yopilgan (o'rin qo'shilsa qayta oladi)
    winner = approve(Application.objects.create(candidate=users[5], group=running), admin)
    waiting = approve(Application.objects.create(candidate=users[4], group=running), admin)
    mark_paid(winner.invoices.get(), "demo")
    _live_sessions(running, admin, now)
    return groups, users


def _live_sessions(group, admin, now):
    """Birinchi jonli dars o'tkazilgan (yozuvi bilan), ikkinchisi bugun kechqurun."""
    sessions = list(group.live_sessions.select_related("lesson").order_by("lesson__module__order", "lesson__order"))
    if sessions:
        held = sessions[0]
        held.starts_at = now - timedelta(days=7)
        held.join_url = "https://zoom.us/j/1000000001"
        held.recording_url = "https://example.uz/yozuvlar/jonli-1.mp4"
        held.held_at, held.held_by = now - timedelta(days=7) + timedelta(minutes=95), admin
        held.save()
    if len(sessions) > 1:
        today_one = sessions[1]
        local = timezone.localtime(now)
        today_one.starts_at = local.replace(hour=18, minute=0, second=0, microsecond=0) + timedelta(
            days=0 if local.hour < 17 else 1)
        today_one.join_url = "https://zoom.us/j/1000000002"
        today_one.save()
