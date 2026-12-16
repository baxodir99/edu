"""Sertifikat berish (10a) — admin belgilaydi, tizim tavsiya qiladi (foydalanuvchi qarori, 2026-12-16).

- Tavsiya: barcha darslar bajarilgan va barcha bo'lim testlari o'tilgan (10b da yakuniy imtihon qo'shiladi).
- "Beriladi" → sertifikat (raqam, qayd raqami, PDF); "berilmaydi" → talabada "o'tolmadingiz".
- Berilgan sertifikatni o'chirib bo'lmaydi — faqat bekor qilinadi (raqami qayta ishlatilmaydi).
- Guruhdagi hammaga qaror qilingach guruh chati yopiladi (`discussions.services.chat.close`).

Raqamlar: sertifikat raqami = max(oraliq boshi, eng katta raqam) + 1 (tarix bo'yicha); qayd raqami = max(oraliq
boshi, shu yildagi eng katta) + 1. Bekor qilinganlar ham hisobga kiradi. Takrorlanmaslik — bazada UNIQUE; parallel
so'rov to'qnashsa qayta urinadi (PostgreSQL'da Sozlamalar qatori qulflanadi).
"""
import logging
import secrets

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.discussions.models import GroupChat
from apps.discussions.services import chat as chat_service
from apps.learning.models import CertificateDecision, Enrollment
from apps.siteconfig.models import SiteConfig
from apps.siteconfig.services import config as siteconfig

from ..models import Certificate
from . import pdf

logger = logging.getLogger(__name__)
RETRIES = 5

ALREADY = "sertifikat allaqachon berilgan"
ISSUED_FIRST = "sertifikat berilgan — avval uni bekor qiling"
NO_GROUP = "tekin kursda sertifikat yo'q"


def recommendation(snap):
    """(tavsiya qilinadimi, sabablar)."""
    reasons = []
    left = sum(1 for row in snap.rows if not row.done)
    if left:
        reasons.append(f"{left} ta dars bajarilmagan")
    failed = sum(1 for exam in snap.exams if not exam.passed)
    if failed:
        reasons.append(f"{failed} ta bo'lim testi o'tilmagan")
    if snap.final is not None and not snap.final.passed:
        reasons.append("yakuniy imtihondan o'tolmadi" if snap.final.status == "failed"
                       else "yakuniy imtihon topshirilmagan")
    if not snap.rows:
        reasons.append("kursda dars yo'q")
    return not reasons, reasons


def valid_certificate(enrollment):
    return enrollment.certificates.filter(revoked_at__isnull=True).first()


def _names(user):
    citizen = getattr(user, "citizen", None)
    if citizen:
        return citizen.last_name, citizen.first_name, citizen.middle_name, citizen.pinfl
    parts = (user.full_name or "").split()
    return (parts[0] if parts else ""), " ".join(parts[1:2]), " ".join(parts[2:]), ""


def _numbers(year):
    SiteConfig.objects.get_or_create(pk=1)
    config = SiteConfig.objects.select_for_update().get(pk=1)
    top = Certificate.objects.aggregate(m=Max("number"))["m"] or 0
    top_year = Certificate.objects.filter(register_year=year).aggregate(m=Max("register_number"))["m"] or 0
    return (max(config.certificate_number_start, top) + 1,
            max(config.certificate_register_start, top_year) + 1)


def render(certificate):
    config = siteconfig.get()
    content = pdf.render(certificate, config.certificate_signer_title, config.certificate_signer_name)
    if certificate.pdf:
        certificate.pdf.delete(save=False)
    certificate.pdf.save(f"{certificate.code}.pdf", ContentFile(content), save=False)
    certificate.save(update_fields=["pdf", "updated_at"])


def _create(enrollment, actor, issued_on):
    group, user = enrollment.group, enrollment.user
    last, first, middle, pinfl = _names(user)
    for attempt in range(RETRIES):
        try:
            with transaction.atomic():
                number, register = _numbers(issued_on.year)
                return Certificate.objects.create(
                    enrollment=enrollment, user=user, course=enrollment.course, group=group, number=number,
                    register_year=issued_on.year, register_number=register, code=secrets.token_hex(16),
                    last_name=last, first_name=first, middle_name=middle, pinfl=pinfl,
                    course_title=enrollment.course.title, hours=enrollment.course.hours or 0,
                    starts_on=group.starts_on, ends_on=group.ends_on, issued_on=issued_on, issued_by=actor,
                )
        except IntegrityError:
            if valid_certificate(enrollment):
                raise
            logger.info("Sertifikat raqami band edi, qayta urinish %s", attempt + 1)
    raise IntegrityError("Sertifikat raqamini olib bo'lmadi.")


def _decide(enrollment, decision, actor, note=""):
    enrollment.certificate_decision = decision
    enrollment.decided_at = timezone.now() if decision else None
    enrollment.decided_by = actor if decision else None
    enrollment.decision_note = note[:255]
    enrollment.save(update_fields=["certificate_decision", "decided_at", "decided_by", "decision_note",
                                   "updated_at"])


def issue(enrollment, actor, issued_on=None):
    """Sertifikat. Qaytaradi: (sertifikat | None, xato matni | None)."""
    if enrollment.group_id is None:
        return None, NO_GROUP
    if valid_certificate(enrollment):
        return None, ALREADY
    certificate = _create(enrollment, actor, issued_on or timezone.localdate())
    render(certificate)
    _decide(enrollment, CertificateDecision.ISSUED, actor)
    from apps.notifications.services import notify

    notify.certificate_issued(certificate)
    return certificate, None


def deny(enrollment, actor, note=""):
    if enrollment.group_id is None:
        return NO_GROUP
    if valid_certificate(enrollment):
        return ISSUED_FIRST
    _decide(enrollment, CertificateDecision.DENIED, actor, note)
    return None


def clear(enrollment, actor):
    if valid_certificate(enrollment):
        return ISSUED_FIRST
    _decide(enrollment, "", actor)
    return None


def revoke(certificate, actor, reason):
    """Bekor qilish: raqam band qoladi, tekshirish sahifasida "bekor qilingan". Qaror bo'shatiladi."""
    if certificate.revoked_at:
        return False
    with transaction.atomic():
        certificate.revoked_at, certificate.revoked_by = timezone.now(), actor
        certificate.revoked_reason = reason[:255]
        certificate.save(update_fields=["revoked_at", "revoked_by", "revoked_reason", "updated_at"])
        _decide(certificate.enrollment, "", actor)
    return True


def close_chat_if_done(group, actor):
    """Guruhdagi hammaga qaror qilingan bo'lsa — chat yopiladi. Yopildimi — True."""
    if Enrollment.objects.filter(group=group, certificate_decision="").exists():
        return False
    chat = GroupChat.objects.filter(group=group).first()
    return bool(chat) and chat_service.close(chat, actor)
