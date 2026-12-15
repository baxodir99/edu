"""Guruh chati: kim o'qiydi/yozadi, xabar yuborish, moderatsiya, "javobsiz" xabarlar.

Ruxsat:
- talaba — o'sha guruhda o'qisa (`Enrollment`), chat yopilmagan bo'lsa yozadi;
- xodim — guruh mentori yoki rolida "muhokamalar" ruxsati bor (admin API tekshiradi, `access`).
Xodim xabari talabaga "Mentor" belgisi bilan ko'rinadi.
"""
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import Kind
from apps.common import limits
from apps.common.exceptions import ApiError

from ..models import TEXT_MAX, GroupChat, Message, MessageReport, ReportStatus

# talaba: daqiqasiga 10 ta, kuniga 200 ta xabar
POST_LIMITS = ((limits.MINUTE, 10), (limits.DAY, 200))


def _error(code, message, http=status.HTTP_422_UNPROCESSABLE_ENTITY, **extra):
    return ApiError(code, message, status_code=http, **extra)


def chat_of(group):
    chat, _ = GroupChat.objects.get_or_create(group=group)
    return chat


def is_staff_message(message):
    return message.author.kind == Kind.STAFF


def visible_messages(chat, *, staff):
    """O'chirilganlar hech kimga ko'rinmaydi; yashirilganlar — faqat xodimlarga."""
    qs = chat.messages.filter(deleted_at__isnull=True).select_related("author", "reply_to__author")
    return qs if staff else qs.filter(hidden_at__isnull=True)


def unanswered(queryset):
    """Talabaning asosiy xabari (javob emas), xodim hali javob yozmagan."""
    staff_reply = Message.objects.filter(reply_to=OuterRef("pk"), author__kind=Kind.STAFF, deleted_at__isnull=True)
    return (queryset.filter(author__kind=Kind.CANDIDATE, reply_to__isnull=True, hidden_at__isnull=True)
            .filter(~Exists(staff_reply)))


def _clean_text(text):
    text = (text or "").strip()
    if not text:
        raise ApiError("validation_error", "Xabar bo'sh.", status_code=status.HTTP_400_BAD_REQUEST,
                       fields={"text": ["Xabar bo'sh."]})
    if len(text) > TEXT_MAX:
        raise ApiError("validation_error", f"Xabar {TEXT_MAX} belgidan oshmasin.",
                       status_code=status.HTTP_400_BAD_REQUEST, fields={"text": ["Juda uzun."]})
    return text


def post(chat, author, text, reply_to_id=None):
    if chat.is_closed:
        raise _error("chat_closed", "Muhokama yopilgan: guruh yakunlangan.")
    text = _clean_text(text)
    reply_to = None
    if reply_to_id:
        reply_to = chat.messages.filter(pk=reply_to_id, deleted_at__isnull=True).first()
        if reply_to is None or (author.kind != Kind.STAFF and reply_to.hidden_at):
            raise _error("not_found", "Javob berilayotgan xabar topilmadi.")
    if author.kind != Kind.STAFF:
        scopes = [(f"chat:{author.pk}", POST_LIMITS)]
        wait = limits.wait(scopes)
        if wait:
            raise _error("too_many_requests", "Juda tez yozyapsiz, biroz kuting.", status.HTTP_429_TOO_MANY_REQUESTS,
                         retry_after=wait)
        limits.hit(scopes)
    return Message.objects.create(chat=chat, author=author, text=text, reply_to=reply_to)


def delete_own(message, user):
    if message.author_id != user.pk:
        raise _error("forbidden", "Faqat o'z xabaringizni o'chira olasiz.", status.HTTP_403_FORBIDDEN)
    if message.chat.is_closed:
        raise _error("chat_closed", "Muhokama yopilgan: guruh yakunlangan.")
    soft_delete(message, user)


def soft_delete(message, user):
    """O'chiradi; ochiq shikoyatlar "qabul qilindi" bo'ladi."""
    now = timezone.now()
    with transaction.atomic():
        message.deleted_at, message.deleted_by = now, user
        message.save(update_fields=["deleted_at", "deleted_by", "updated_at"])
        message.reports.filter(status=ReportStatus.OPEN).update(status=ReportStatus.ACCEPTED, resolved_by=user,
                                                                resolved_at=now, updated_at=now)


def set_pinned(message, user, pinned):
    if bool(message.pinned_at) == pinned:
        return False
    message.pinned_at, message.pinned_by = (timezone.now(), user) if pinned else (None, None)
    message.save(update_fields=["pinned_at", "pinned_by", "updated_at"])
    return True


def set_hidden(message, user, hidden):
    if bool(message.hidden_at) == hidden:
        return False
    now = timezone.now()
    with transaction.atomic():
        message.hidden_at, message.hidden_by = (now, user) if hidden else (None, None)
        message.save(update_fields=["hidden_at", "hidden_by", "updated_at"])
        if hidden:
            message.reports.filter(status=ReportStatus.OPEN).update(status=ReportStatus.ACCEPTED, resolved_by=user,
                                                                    resolved_at=now, updated_at=now)
    return True


def report(message, user, reason, comment=""):
    if message.author_id == user.pk:
        raise _error("not_allowed", "O'z xabaringizga shikoyat qilib bo'lmaydi.")
    try:
        with transaction.atomic():
            return MessageReport.objects.create(message=message, reporter=user, reason=reason, comment=comment)
    except IntegrityError:
        raise _error("already_reported", "Bu xabarga allaqachon shikoyat qilgansiz.") from None


def reject_report(item, user):
    if item.status != ReportStatus.OPEN:
        raise _error("not_allowed", "Shikoyat allaqachon ko'rib chiqilgan.")
    item.status, item.resolved_by, item.resolved_at = ReportStatus.REJECTED, user, timezone.now()
    item.save(update_fields=["status", "resolved_by", "resolved_at", "updated_at"])


def close(chat, user=None):
    """Chatni yopadi (10-bosqich: guruhga sertifikatlar berilganda ham shu chaqiriladi)."""
    if chat.is_closed:
        return False
    chat.closed_at, chat.closed_by = timezone.now(), user
    chat.save(update_fields=["closed_at", "closed_by", "updated_at"])
    return True


def reopen(chat):
    if not chat.is_closed:
        return False
    chat.closed_at, chat.closed_by = None, None
    chat.save(update_fields=["closed_at", "closed_by", "updated_at"])
    return True


def page_by_cursor(queryset, *, before=None, after=None, limit=50):
    """Chat varaqlash (vaqt bo'yicha). `before` — shu xabardan eskilar (yuqoriga varaqlash), `after` —
    yangilari (yangi xabarlarni so'rash). Natija eskidan yangiga; `has_more` — yana bormi."""
    qs = queryset
    if after is not None:
        qs = qs.filter(Q(created_at__gt=after.created_at) | Q(created_at=after.created_at, pk__gt=after.pk))
        rows = list(qs.order_by("created_at", "pk")[:limit + 1])
        return rows[:limit], len(rows) > limit
    if before is not None:
        qs = qs.filter(Q(created_at__lt=before.created_at) | Q(created_at=before.created_at, pk__lt=before.pk))
    rows = list(qs.order_by("-created_at", "-pk")[:limit + 1])
    return list(reversed(rows[:limit])), len(rows) > limit
