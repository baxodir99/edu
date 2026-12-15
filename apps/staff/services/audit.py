"""Amallar jurnali: admin API'dagi har o'zgartirish shu yerga yoziladi.

    audit.record(request, "application.approve", f"Arizani tasdiqladi: {app.candidate}", app)
"""
from apps.common.limits import client_ip

from ..models import AuditLog


def record(request, action, summary, target=None, *, actor=None, **meta):
    """`actor` — so'rovda hali foydalanuvchi bo'lmasa (kirish paytida)."""
    if actor is None and getattr(request.user, "is_authenticated", False):
        actor = request.user
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        summary=str(summary)[:255],
        target_type=target._meta.model_name if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        meta=meta or None,
        ip=client_ip(request) or None,
    )
