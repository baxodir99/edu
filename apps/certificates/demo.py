"""`seed_demo` uchun: tugagan oqim — bir talabaga sertifikat berilgan, ikkinchisiga "berilmaydi", chat yopilgan."""
from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import Kind, User
from apps.admissions.models import CourseGroup
from apps.admissions.services.importer import _attach
from apps.courses.models import Course, CourseAccess
from apps.discussions.services import chat as chat_service
from apps.learning.models import Enrollment

from .models import Certificate
from .services import issuing


def clear():
    for certificate in Certificate.objects.all():
        certificate.pdf.delete(save=False)
    Certificate.objects.all().delete()


def seed(admin=None):
    course = Course.objects.filter(access=CourseAccess.GROUP).order_by("-order").first()
    students = list(User.objects.filter(kind=Kind.CANDIDATE, phone__startswith="99890100000").order_by("-phone")[:2])
    if course is None or len(students) < 2:
        return None
    now = timezone.now()
    today = now.date()
    group = CourseGroup.objects.create(
        course=course, title=f"{course.category} — oldingi oqim (tugagan)", starts_on=today - timedelta(days=75),
        ends_on=today - timedelta(days=10), capacity=30, admission_opens_at=now - timedelta(days=110),
        admission_closes_at=now - timedelta(days=80), is_published=False,
    )
    if course.mentor.user_id:
        group.mentors.add(course.mentor.user_id)
    for user in students:
        _attach(group, user, admin, now - timedelta(days=80))
    given, denied = (Enrollment.objects.get(group=group, user=user) for user in students)
    issuing.issue(given, admin, group.ends_on + timedelta(days=2))
    issuing.deny(denied, admin, "Bo'lim testlari topshirilmagan")
    chat_service.chat_of(group)
    issuing.close_chat_if_done(group, admin)
    return group
