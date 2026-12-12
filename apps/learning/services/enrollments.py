"""Kursga yozilish. Tekin (ochiq) kursga — nomzodning o'zi; pullik guruhga — to'lovdan keyin (4-bosqich)."""
from django.db import IntegrityError, transaction
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.courses.models import Course, CourseAccess

from ..models import Enrollment


def enroll_open(user, course_id):
    """(enrollment, created). Qayta chaqirilsa — mavjudini qaytaradi."""
    course = Course.objects.filter(pk=course_id, is_published=True).first() if is_uuid(course_id) else None
    if course is None:
        raise ApiError("not_found", "Kurs topilmadi.", status_code=status.HTTP_404_NOT_FOUND)
    if course.access != CourseAccess.OPEN:
        raise ApiError("course_requires_application",
                       "Bu kurs pullik: guruhni tanlab ariza topshiring.",
                       status_code=status.HTTP_409_CONFLICT)
    existing = Enrollment.objects.filter(user=user, course=course, group__isnull=True).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            return Enrollment.objects.create(user=user, course=course), True
    except IntegrityError:  # parallel so'rov
        return Enrollment.objects.get(user=user, course=course, group__isnull=True), False

