"""Ariza: topshirish, admin tasdiqlashi / rad etishi.

Qoidalar (REJA.md):
- ariza faqat qabul ochiq va joy bor paytda; joy = to'laganlar soni;
- bitta kursga bir vaqtda bitta faol (ko'rib chiqilayotgan / tasdiqlangan) ariza;
- rad etilgandan keyin qayta topshirish mumkin (yangi ariza) — qabul va joy bo'lsa.
"""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import User
from apps.common.exceptions import ApiError
from apps.learning.models import Enrollment, EnrollmentStatus
from apps.payments.services import invoices

from ..models import ACTIVE_STATUSES, Application, ApplicationStatus, CourseGroup


def _conflict(code, detail, **extra):
    return ApiError(code, detail, status_code=status.HTTP_409_CONFLICT, **extra)


def open_group(group_id):
    try:
        return CourseGroup.objects.select_related("course").get(
            pk=group_id, is_published=True, course__is_published=True
        )
    except (CourseGroup.DoesNotExist, ValidationError, ValueError, TypeError):  # yo'q yoki noto'g'ri UUID
        raise ApiError("not_found", "Guruh topilmadi.", status_code=status.HTTP_404_NOT_FOUND,
                       fields={"group_id": ["Guruh topilmadi."]}) from None


def ensure_seats(group):
    if group.paid_count >= group.capacity:
        raise _conflict("group_full", "Guruhda bo'sh o'rin qolmadi.")


def submit(user, group_id, language_certificate=None):
    group = open_group(group_id)
    if not group.admission_open():
        raise _conflict("admission_closed", "Bu guruhga ariza qabul qilish yopiq.")
    ensure_seats(group)
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)  # bir nomzodning parallel so'rovlari navbatda
        if Application.objects.filter(candidate=user, group__course=group.course,
                                      status__in=ACTIVE_STATUSES).exists():
            raise _conflict("already_applied", "Bu kursga arizangiz ko'rib chiqilmoqda yoki tasdiqlangan.")
        if Enrollment.objects.filter(user=user, course=group.course, status=EnrollmentStatus.ACTIVE).exists():
            raise _conflict("already_enrolled", "Siz bu kursda o'qiyapsiz.")
        try:
            with transaction.atomic():
                return Application.objects.create(
                    candidate=user, group=group, language_certificate=language_certificate or "",
                )
        except IntegrityError:
            raise _conflict("already_applied", "Bu guruhga arizangiz bor.") from None


def approve(application, reviewer):
    if application.status != ApplicationStatus.PENDING:
        raise ValueError("Faqat ko'rib chiqilayotgan arizani tasdiqlash mumkin.")
    if application.group.paid_count >= application.group.capacity:
        raise ValueError("Guruhda bo'sh o'rin qolmadi.")
    application.status = ApplicationStatus.APPROVED
    application.reject_reason = ""
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reject_reason", "reviewed_by", "reviewed_at", "updated_at"])
    invoices.issue(application)
    return application


def reject(application, reviewer, reason):
    if not reason.strip():
        raise ValueError("Rad etish sababini yozing — u nomzodga ko'rsatiladi.")
    if application.status == ApplicationStatus.REJECTED:
        raise ValueError("Ariza allaqachon rad etilgan.")
    if application.paid_at:
        raise ValueError("To'langan arizani rad etib bo'lmaydi.")
    invoices.cancel_pending(application, reason.strip())
    application.status = ApplicationStatus.REJECTED
    application.reject_reason = reason.strip()
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reject_reason", "reviewed_by", "reviewed_at", "updated_at"])
    return application


def note_for(application):
    """"Arizalarim"da ko'rinadigan izoh."""
    if application.status == ApplicationStatus.REJECTED:
        return application.reject_reason
    if application.status == ApplicationStatus.APPROVED:
        if application.paid_at:
            return f"To'langan. Guruh {application.group.starts_on:%d.%m.%Y} da boshlanadi."
        return "Tasdiqlandi. \"To'lovlar\" bo'limida invoice bo'yicha to'lang."
    return "Hujjatlaringiz ko'rib chiqilmoqda."
