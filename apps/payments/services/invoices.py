"""Invoice hayoti: ochish → to'lash → o'qishga yozish; muddat o'tishi va guruh yopilishi.

Qoidalar (REJA.md):
- ariza tasdiqlanganda invoice ochiladi, 30 kun amal qiladi;
- to'langach — `Application.paid_at` va guruhga `Enrollment`;
- joy to'ldi (to'laganlar = o'rinlar) yoki qabul yopildi → to'lanmagan invoice'lar
  bekor, ko'rib chiqilmagan va to'lanmagan arizalar rad etiladi;
- muddati o'tgan invoice → ariza rad etiladi (qabul ochiq bo'lsa qayta topshiradi).

To'lov belgisi faqat `mark_paid()` orqali qo'yiladi (webhook, cron, admin, mock).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.admissions.models import ACTIVE_STATUSES, Application, ApplicationStatus, CloseReason, CourseGroup
from apps.integrations import billing
from apps.integrations.base import IntegrationError
from apps.learning.models import Enrollment

from ..models import Invoice, InvoiceStatus

logger = logging.getLogger(__name__)

REASON_FULL = "Guruhda joylar to'ldi."
REASON_CLOSED = "Ariza qabul qilish muddati tugadi."
REASON_EXPIRED = "To'lov muddati o'tdi. Qabul ochiq bo'lsa qayta topshirishingiz mumkin."
CHECK_BATCH = 300


def issue(application):
    """Tasdiqlangan arizaga invoice. Narx 0 bo'lsa — darhol to'langan."""
    invoice = Invoice.objects.create(
        application=application, user=application.candidate, amount=application.group.course.price,
        expires_at=timezone.now() + timedelta(days=settings.INVOICE_VALID_DAYS),
    )
    if invoice.amount == 0:
        mark_paid(invoice, "free")
    else:
        open_in_billing(invoice)
    return invoice


def open_in_billing(invoice):
    """Billing'da invoice ochadi. Xato bo'lsa `last_error` ga yozadi — cron qayta urinadi."""
    if invoice.number or invoice.status != InvoiceStatus.PENDING:
        return invoice
    user = invoice.user
    citizen = getattr(user, "citizen", None)
    group = invoice.application.group
    try:
        created = billing.create_invoice(
            passport_series=citizen.passport_series if citizen else "",
            passport_number=citizen.passport_number if citizen else "",
            pinfl=citizen.pinfl if citizen else "", phone=user.phone, amount=invoice.amount,
            note=f"{settings.BILLING_NOTE_TEXT}: {group.course.title} ({group.title})",
        )
    except IntegrationError as exc:
        invoice.last_error = str(exc)[:255]
        invoice.save(update_fields=["last_error", "updated_at"])
        logger.warning("Invoice billing'da ochilmadi | invoice=%s | %s", invoice.pk, type(exc).__name__)
        return invoice
    invoice.number, invoice.billing_id = created.number, created.billing_id
    invoice.pay_url, invoice.last_error = created.pay_url or "", ""
    invoice.save(update_fields=["number", "billing_id", "pay_url", "last_error", "updated_at"])
    return invoice


def mark_paid(invoice, source):
    """To'landi deb belgilaydi. Haqiqatan o'zgargan bo'lsa True.

    Bekor qilingan / muddati o'tgan invoice to'lansa yoki joy qolmagan bo'lsa —
    to'lov yoziladi, lekin o'qishga yozilmaydi: `needs_attention` (admin hal qiladi).
    """
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if invoice.paid_at:
            return False
        application = Application.objects.select_for_update().select_related("group").get(
            pk=invoice.application_id)
        group = application.group
        conflict = (invoice.status != InvoiceStatus.PENDING
                    or application.status != ApplicationStatus.APPROVED
                    or application.paid_at is not None
                    or group.paid_count >= group.capacity)
        now = timezone.now()
        invoice.status, invoice.paid_at, invoice.paid_source = InvoiceStatus.PAID, now, source
        invoice.needs_attention = conflict
        invoice.save(update_fields=["status", "paid_at", "paid_source", "needs_attention", "updated_at"])
        logger.info("[PAID] invoice=%s | manba=%s | muammo=%s", invoice.pk, source, conflict)
        if conflict:
            return True
        application.paid_at = now
        application.save(update_fields=["paid_at", "updated_at"])
        Enrollment.objects.get_or_create(user=application.candidate, course=group.course, group=group)
        if group.paid_count >= group.capacity:
            close_group(group, REASON_FULL)
    return True


def cancel_pending(application, reason):
    return Invoice.objects.filter(application=application, status=InvoiceStatus.PENDING).update(
        status=InvoiceStatus.CANCELLED, cancel_reason=reason[:255], updated_at=timezone.now())


def _auto_reject(application, reason, code):
    """`code` (CloseReason) — joy ochilsa ilgari tasdiqlanganlar qayta invoice oladi."""
    application.status = ApplicationStatus.REJECTED
    application.reject_reason = reason
    application.closed_reason = code
    application.save(update_fields=["status", "reject_reason", "closed_reason", "updated_at"])


CODE_BY_REASON = {REASON_FULL: CloseReason.FULL, REASON_CLOSED: CloseReason.CLOSED}


def close_group(group, reason):
    """To'lamagan barcha arizalarni yopadi. Qaytaradi: rad etilgan arizalar soni."""
    open_ones = Application.objects.filter(group=group, status__in=ACTIVE_STATUSES, paid_at__isnull=True)
    count = 0
    for application in open_ones:
        cancel_pending(application, reason)
        _auto_reject(application, reason, CODE_BY_REASON[reason])
        count += 1
    return count


def expire_overdue(now=None):
    now = now or timezone.now()
    count = 0
    for invoice in Invoice.objects.filter(status=InvoiceStatus.PENDING, expires_at__lte=now).select_related("application"):
        with transaction.atomic():
            invoice.status = InvoiceStatus.EXPIRED
            invoice.save(update_fields=["status", "updated_at"])
            application = invoice.application
            if application.status == ApplicationStatus.APPROVED and not application.paid_at:
                _auto_reject(application, REASON_EXPIRED, CloseReason.EXPIRED)
        count += 1
    return count


def close_finished_groups(now=None):
    """Qabuli tugagan yoki to'lgan guruhlarda qolgan arizalarni yopadi."""
    now = now or timezone.now()
    total = 0
    groups = CourseGroup.objects.filter(
        applications__status__in=ACTIVE_STATUSES, applications__paid_at__isnull=True).distinct()
    for group in groups:
        if group.paid_count >= group.capacity:
            total += close_group(group, REASON_FULL)
        elif group.admission_closes_at <= now:
            total += close_group(group, REASON_CLOSED)
    return total


def retry_unopened():
    pending = Invoice.objects.filter(status=InvoiceStatus.PENDING, number__isnull=True).select_related(
        "user__citizen", "application__group__course")
    opened = 0
    for invoice in pending:
        if open_in_billing(invoice).number:
            opened += 1
    return opened


def check_pending(limit=CHECK_BATCH, now=None):
    """Billing'dan to'langanlarini topadi. Qaytaradi: (to'langan, hali to'lanmagan, xato).

    Yaqinda bekor qilingan / muddati o'tganlar ham tekshiriladi: billing ularni bilmaydi,
    talaba baribir to'lashi mumkin — bunday to'lov `needs_attention` bo'lib chiqadi.
    """
    now = now or timezone.now()
    recent = now - timedelta(days=settings.INVOICE_VALID_DAYS)
    candidates = Invoice.objects.filter(number__isnull=False).filter(
        Q(status=InvoiceStatus.PENDING)
        | Q(status__in=[InvoiceStatus.EXPIRED, InvoiceStatus.CANCELLED], updated_at__gte=recent))
    paid = unpaid = errors = 0
    for invoice in candidates.order_by("created_at")[:limit]:
        try:
            if billing.is_paid(invoice.number):
                mark_paid(invoice, "billing_check")
                paid += 1
            else:
                unpaid += 1
        except IntegrationError:
            errors += 1
    return paid, unpaid, errors
