"""Xabar shakli. Talaba API'sida vaqt epoch ms (`newD` dagi `DiscussionPost`), admin API'sida ISO."""
from apps.accounts.models import Kind

QUOTE = 140


def _ms(value):
    return int(value.timestamp() * 1000) if value else None


def message_body(message, user, *, iso=False):
    when = (lambda value: value) if iso else _ms
    reply = message.reply_to
    return {
        "id": message.pk,
        "author": message.author.full_name,
        "author_id": message.author_id,
        "mentor": message.author.kind == Kind.STAFF,           # xodim xabari — "Mentor" belgisi
        "mine": message.author_id == user.pk,
        "text": message.text,
        "created_at": when(message.created_at),
        "pinned": message.pinned_at is not None,
        "reply_to": None if reply is None else {
            "id": reply.pk, "author": reply.author.full_name, "mentor": reply.author.kind == Kind.STAFF,
            # o'chirilgan/yashirilgan xabar iqtibosi ko'rsatilmaydi
            "text": None if (reply.deleted_at or reply.hidden_at) else reply.text[:QUOTE],
        },
    }
