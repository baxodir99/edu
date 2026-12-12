from datetime import date, timedelta

from django.utils import timezone

from ..models import CourseGroup


def make_group(course, title="Sinov guruhi", **extra):
    now = timezone.now()
    values = dict(
        course=course, title=title, starts_on=date.today() + timedelta(days=30),
        ends_on=date.today() + timedelta(days=90), capacity=200, price=1_500_000,
        admission_opens_at=now - timedelta(days=1), admission_closes_at=now + timedelta(days=10),
        is_published=True,
    )
    values.update(extra)
    return CourseGroup.objects.create(**values)

