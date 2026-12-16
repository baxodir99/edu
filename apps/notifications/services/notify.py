"""Bildirishnoma yaratish va SMS/email yuborish.

Yuborish tranzaksiyadan keyin (`on_commit`) va sinxron — Celery 11-bosqichda. Tashqi xato bildirishnomani
bekor qilmaydi: holati `sms`/`email` maydonida (`failed`), sayt ichidagisi baribir qoladi.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.integrations import sms
from apps.integrations.base import IntegrationError
from apps.siteconfig.services import config as siteconfig

from ..models import CHANNELS, Delivery, Kind, Notification

logger = logging.getLogger(__name__)


def _site(path=""):
    return f" {settings.SITE_URL.rstrip('/')}{path}" if settings.SITE_URL else ""


def create(user, kind, title, body, data=None, sms_text=None):
    note = Notification.objects.create(user=user, kind=kind, title=title[:255], body=body, data=data or {})
    transaction.on_commit(lambda: deliver(note, sms_text))
    return note


def deliver(note, sms_text=None):
    user, channels, fields = note.user, CHANNELS[note.kind], []
    if "sms" in channels:
        if not (settings.NOTIFY_SMS and user.is_active and user.phone):
            note.sms = Delivery.SKIPPED
        else:
            try:
                sms.send(user.phone, sms_text or note.body)
                note.sms = Delivery.SENT
            except IntegrationError as exc:
                logger.warning("Bildirishnoma SMS yuborilmadi | %s", type(exc).__name__)
                note.sms = Delivery.FAILED
        fields.append("sms")
    if "email" in channels:
        if not (settings.NOTIFY_EMAIL and user.is_active and user.email):
            note.email = Delivery.SKIPPED
        else:
            try:
                send_mail(note.title, note.body, None, [user.email])
                note.email = Delivery.SENT
            except Exception as exc:   # noqa: BLE001 — pochta xizmati xatosining turi har xil
                logger.warning("Bildirishnoma xati yuborilmadi | %s", type(exc).__name__)
                note.email = Delivery.FAILED
        fields.append("email")
    if fields:
        Notification.objects.filter(pk=note.pk).update(**{name: getattr(note, name) for name in fields})


# ── hodisalar ──

def task_reviewed(submission):
    """Mentor topshiriqni qabul qildi yoki qaytardi (sayt + email)."""
    enrollment, lesson = submission.enrollment, submission.lesson
    accepted = submission.status == "accepted"
    title = "Topshiriq qabul qilindi" if accepted else "Topshiriq qaytarildi"
    body = f"\"{enrollment.course.title}\" kursi, \"{lesson.title}\" topshirig'i: " + (
        "mentor qabul qildi." if accepted else "mentor qaytardi — tuzatib qayta yuboring.")
    if submission.mentor_comment:
        body += f"\nMentor izohi: {submission.mentor_comment}"
    return create(enrollment.user, Kind.TASK_REVIEWED, title, body + _site(),
                  {"course_id": str(enrollment.course_id), "lesson_id": str(lesson.pk), "status": submission.status})


def certificate_issued(certificate):
    """Sertifikat berildi (sayt + SMS + email)."""
    text = (f"\"{certificate.course_title}\" kursi bo'yicha {certificate.display_number} raqamli sertifikat berildi. "
            f"\"Sertifikatlarim\" bo'limidan yuklab oling.")
    return create(certificate.user, Kind.CERTIFICATE_ISSUED, "Sertifikat berildi", text + _site(),
                  {"certificate_id": str(certificate.pk), "course_id": str(certificate.course_id)},
                  sms_text=text + _site())


def live_reminders(now=None):
    """Boshlanishiga `live_reminder_min` daqiqa qolgan jonli darslar (sayt + SMS). Har seansga bir marta
    (`LiveSession.reminded_at`). Cron: `send_live_reminders` (har 5 daqiqada). Qaytaradi: yuborilganlar soni."""
    from apps.learning.models import Enrollment, EnrollmentStatus, LiveSession

    config = siteconfig.get()
    minutes = config.live_reminder_min
    if not minutes:
        return 0
    now = now or timezone.now()
    sessions = (LiveSession.objects.filter(starts_at__gt=now, starts_at__lte=now + timedelta(minutes=minutes),
                                           held_at__isnull=True, reminded_at__isnull=True,
                                           group__ends_on__gte=timezone.localdate(now))
                .select_related("group__course", "lesson"))
    # havola saytda yashirilgan bo'lsa (Sozlamalar: `live_link_before_min`), SMS'da ham berilmaydi
    link_open = not config.live_link_before_min or minutes <= config.live_link_before_min
    count = 0
    for session in sessions:
        if not LiveSession.objects.filter(pk=session.pk, reminded_at__isnull=True).update(reminded_at=now):
            continue                                    # parallel cron olib bo'ldi
        start = timezone.localtime(session.starts_at)
        when = (f"bugun {start:%H:%M}" if start.date() == timezone.localdate(now) else f"{start:%d.%m.%Y %H:%M}")
        text = f"\"{session.lesson.title}\" jonli darsi {when} da boshlanadi."
        if session.join_url and link_open:
            text += f" Havola: {session.join_url}"
        else:
            text += " Havola saytda dars sahifasida."
        users = (Enrollment.objects.filter(group=session.group, status=EnrollmentStatus.ACTIVE)
                 .select_related("user", "course"))
        for enrollment in users:
            create(enrollment.user, Kind.LIVE_REMINDER, "Jonli dars eslatmasi", text,
                   {"course_id": str(enrollment.course_id), "lesson_id": str(session.lesson_id),
                    "starts_at": session.starts_at.isoformat()})
            count += 1
    return count
