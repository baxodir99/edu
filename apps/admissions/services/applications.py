"""Ariza: topshirish, admin tasdiqlashi / rad etishi.

Qoidalar (REJA.md):
- ariza faqat qabul ochiq va joy bor paytda; joy = to'laganlar soni;
- bitta kursga bir vaqtda bitta faol (ko'rib chiqilayotgan / tasdiqlangan) ariza;
- rad etilgandan keyin qayta topshirish mumkin (yangi ariza) — qabul va joy bo'lsa;
- tasdiqlangan, lekin joy to'lib / muddat o'tib avtomatik yopilgan ariza — joy qayta
  ochilsa nomzod o'zi "Qayta to'lov olish" bilan yangi invoice oladi, admin qayta
  tasdiqlamaydi; o'rin kim birinchi to'lasa shuniki (foydalanuvchi qarori, 2026-12-12).
"""
import logging

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import User
from apps.common.exceptions import ApiError
from apps.integrations import sms
from apps.integrations.base import IntegrationError
from apps.learning.models import Enrollment, EnrollmentStatus
from apps.payments.services import invoices

from ..models import ACTIVE_STATUSES, REOPENABLE, Application, ApplicationStatus, CourseGroup

logger = logging.getLogger(__name__)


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
    application.reviewed_at = application.approved_at = timezone.now()
    application.save(update_fields=["status", "reject_reason", "reviewed_by", "reviewed_at", "approved_at",
                                    "updated_at"])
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
    application.closed_reason = ""          # admin qarori — qayta invoice huquqi yo'q
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reject_reason", "closed_reason", "reviewed_by", "reviewed_at",
                                    "updated_at"])
    return application


def reinvoice_blocker(application, now=None):
    """Nega qayta invoice olib bo'lmaydi — (kod, matn); mumkin bo'lsa None."""
    if not (application.status == ApplicationStatus.REJECTED and application.approved_at
            and application.closed_reason in REOPENABLE and application.paid_at is None):
        return "reinvoice_not_allowed", "Bu ariza bo'yicha qayta to'lov olib bo'lmaydi."
    group = application.group
    if not group.admission_open(now):
        return "admission_closed", "Bu guruhga qabul yopiq."
    if group.paid_count >= group.capacity:
        return "group_full", "Guruhda bo'sh o'rin qolmadi."
    user = application.candidate
    if Application.objects.filter(candidate=user, group__course_id=group.course_id,
                                  status__in=ACTIVE_STATUSES).exclude(pk=application.pk).exists():
        return "already_applied", "Bu kursga boshqa arizangiz ko'rib chiqilmoqda yoki tasdiqlangan."
    if Enrollment.objects.filter(user=user, course_id=group.course_id, status=EnrollmentStatus.ACTIVE).exists():
        return "already_enrolled", "Siz bu kursda o'qiyapsiz."
    return None


def can_reinvoice(application):
    return reinvoice_blocker(application) is None


def reinvoice(user, application_id):
    """"Qayta to'lov olish": ariza yana tasdiqlangan bo'ladi va yangi invoice ochiladi."""
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        try:
            application = (Application.objects.select_for_update().select_related("group__course")
                           .get(pk=application_id, candidate=user))
        except (Application.DoesNotExist, ValidationError, ValueError, TypeError):
            raise ApiError("not_found", "Ariza topilmadi.", status_code=status.HTTP_404_NOT_FOUND) from None
        blocker = reinvoice_blocker(application)
        if blocker:
            raise _conflict(*blocker)
        application.status = ApplicationStatus.APPROVED
        application.reject_reason = application.closed_reason = ""
        application.save(update_fields=["status", "reject_reason", "closed_reason", "updated_at"])
        invoices.issue(application)
    return application


SEATS_SMS = ("\"{course}\" kursi ({group}) guruhida joy ochildi. Kabinetdagi \"Arizalarim\" bo'limida "
             "\"Qayta to'lov olish\" tugmasini bosing. Joy birinchi to'laganlarga beriladi.")


def reopen_candidates(group):
    """Joy ochilsa xabar oladiganlar: ilgari tasdiqlangan, avtomatik yopilgan, to'lamagan."""
    return [application for application in
            Application.objects.filter(group=group, status=ApplicationStatus.REJECTED, approved_at__isnull=False,
                                       closed_reason__in=REOPENABLE, paid_at__isnull=True)
            .select_related("candidate", "group__course")
            if reinvoice_blocker(application) is None]


def group_changed(group, old_capacity, old_closes_at):
    """Admin o'rin qo'shsa yoki qabul muddatini uzaytirsa — yopilganlarga SMS.

    Qaytaradi: SMS yuborilganlar soni (joy ochilmagan bo'lsa 0).
    """
    more_seats = group.capacity > old_capacity
    longer = group.admission_closes_at > old_closes_at
    if not (more_seats or longer):
        return 0
    sent = 0
    for application in reopen_candidates(group):
        text = SEATS_SMS.format(course=group.course.title, group=group.title)
        try:
            sms.send(application.candidate.phone, text)
            sent += 1
        except IntegrationError:
            logger.warning("Joy ochildi SMS yuborilmadi | ariza=%s", application.pk)
    logger.info("Joy ochildi | guruh=%s | SMS=%s", group.pk, sent)
    return sent


def note_for(application):
    """"Arizalarim"da ko'rinadigan izoh."""
    if application.status == ApplicationStatus.REJECTED:
        if can_reinvoice(application):
            return "Guruhda joy ochildi. \"Qayta to'lov olish\" tugmasini bosing — joy birinchi to'laganlarga."
        return application.reject_reason
    if application.status == ApplicationStatus.APPROVED:
        if application.paid_at:
            return f"To'langan. Guruh {application.group.starts_on:%d.%m.%Y} da boshlanadi."
        return "Tasdiqlandi. \"To'lovlar\" bo'limida invoice bo'yicha to'lang."
    return "Hujjatlaringiz ko'rib chiqilmoqda."
