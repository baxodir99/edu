"""Talaba faolligi: oxirgi faollik vaqti va faol kunlar (admin bosh sahifasi, talabalar ro'yxati).

Talaba o'z kursiga murojaat qilganda (`progress.find_enrollment`, test urinishi) chaqiriladi. Bazaga
har 5 daqiqada ko'pi bilan bir marta yoziladi (kesh).
"""
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import ActivityDay, Enrollment

THROTTLE = 300      # soniya


def touch(enrollment_id):
    key = f"activity:{enrollment_id}"
    if not cache.add(key, 1, THROTTLE):
        return
    now = timezone.now()
    Enrollment.objects.filter(pk=enrollment_id).update(last_activity_at=now)
    try:
        with transaction.atomic():
            ActivityDay.objects.get_or_create(enrollment_id=enrollment_id, day=timezone.localdate(now))
    except IntegrityError:          # parallel so'rov yozib bo'ldi
        pass
