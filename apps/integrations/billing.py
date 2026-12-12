"""Billing (birdarcha) — invoice yaratish va holatini tekshirish.

Manba registration bilan bir xil (`registration/backend/apps/payments/
integrations/billing/client.py`, `services/invoice_check.py`):

- POST {BILLING_URL}login {username, password} → {access_token, access_expires_at, ...}
- POST {BILLING_URL}invoice-create (Bearer) {psser, psnum, imie, phone, amount,
  service_id, note_text} → {"status": 1, "data": {"invoice", "id", "url"}};
  status 0 — rad etildi.
- GET {BILLING_CHECK_URL}/{invoice} (Basic CHECK_TOKEN:) → {"status": "PAID" | ...}

Billing invoice muddatini bilmaydi: 30 kunlik muddat bizda hisoblanadi.

Mock rejim: invoice raqami tasodifiy, to'lov sahifasi yo'q (`pay_url=None`);
holat doim "to'lanmagan" — sinovda admin panel yoki `mock-pay` orqali to'lanadi.
"""
import base64
import logging
import random
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils.dateparse import parse_datetime
from django.utils import timezone

from .base import IntegrationError, IntegrationUnavailable, is_mock

logger = logging.getLogger(__name__)
TOKEN_CACHE_KEY = "billing:token"


@dataclass(frozen=True)
class CreatedInvoice:
    number: str
    billing_id: str
    pay_url: str | None


def _token():
    token = cache.get(TOKEN_CACHE_KEY)
    if token:
        return token
    response = requests.post(
        f"{settings.BILLING_URL}login",
        json={"username": settings.BILLING_LOGIN, "password": settings.BILLING_PASSWORD},
        timeout=settings.BILLING_TIMEOUT,
    )
    response.raise_for_status()
    body = response.json()
    token = body.get("access_token")
    if not token:
        raise IntegrationError("billing: token berilmadi")
    expires = parse_datetime(str(body.get("access_expires_at") or ""))
    ttl = (expires - timezone.now()).total_seconds() - 60 if expires else 600
    cache.set(TOKEN_CACHE_KEY, token, timeout=max(int(ttl), 60))
    return token


def create_invoice(*, passport_series, passport_number, pinfl, phone, amount, note):
    if is_mock():
        number = str(random.randint(10**11, 10**12 - 1))
        return CreatedInvoice(number=number, billing_id=f"mock-{number}", pay_url=None)
    if not settings.BILLING_URL:
        raise IntegrationUnavailable("billing: sozlanmagan")
    try:
        response = requests.post(
            f"{settings.BILLING_URL}invoice-create",
            json={"psser": passport_series, "psnum": passport_number, "imie": pinfl, "phone": phone,
                  "amount": int(amount), "service_id": settings.BILLING_SERVICE_ID, "note_text": note},
            headers={"Authorization": f"Bearer {_token()}"},
            timeout=settings.BILLING_TIMEOUT,
        )
        if response.status_code == 401:  # token eskirgan bo'lishi mumkin — keyingi safar yangisi
            cache.delete(TOKEN_CACHE_KEY)
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("billing invoice-create: %s", type(exc).__name__)  # URL da login bo'lishi mumkin
        raise IntegrationUnavailable("billing: javob yo'q") from None
    data = body.get("data") or {}
    if body.get("status") == 0 or not data.get("invoice"):
        raise IntegrationError(f"billing: rad etildi ({str(body.get('message') or '')[:100]})")
    return CreatedInvoice(number=str(data["invoice"]), billing_id=str(data.get("id") or ""),
                          pay_url=data.get("url") or None)


def is_paid(number):
    """True — billing "PAID" dedi. Xatoda IntegrationUnavailable."""
    if is_mock():
        return False
    credentials = base64.b64encode(f"{settings.BILLING_CHECK_TOKEN}:".encode()).decode()
    try:
        response = requests.get(f"{settings.BILLING_CHECK_URL}/{number}",
                                headers={"Authorization": f"Basic {credentials}"},
                                timeout=settings.BILLING_TIMEOUT)
        return response.json().get("status") == "PAID"
    except (requests.RequestException, ValueError) as exc:
        logger.warning("billing check: %s", type(exc).__name__)
        raise IntegrationUnavailable("billing: javob yo'q") from None
