"""SMS — UZBMB Kannel gateway.

Registration'dagi `apps/certificates/services/sms.py` bilan bir xil: operator
prefiksi bo'yicha SMSC va jo'natuvchi tanlanadi, matn oldiga "UZBMB.UZ " qo'shiladi.
Login/parol hech qachon logga yozilmaydi.

Mock rejimda SMS yuborilmaydi — matn konsolga (logga) chiqadi.
"""
import logging
from urllib.parse import quote

import requests
from django.conf import settings

from .base import IntegrationError, IntegrationUnavailable, is_mock

logger = logging.getLogger(__name__)

SMSC_BY_PREFIX = {
    "99": "SMPPZG1",
    "77": "SMPPZG1",
    "95": "SMPPZG1",
    "93": "SMPPUC3",
    "94": "SMPPUC3",
    "50": "SMPPUC3",
    "97": "SMPPUM1",
    "88": "SMPPUM1",
    "90": "SMPPBL1",
    "91": "SMPPBL1",
    "98": "SMPPERFECT",
}
DEFAULT_SENDER = "5100"
SENDER_BY_PREFIX = {"97": "UZBMB", "88": "UZBMB", "90": "5102", "91": "5102"}
TEXT_PREFIX = "UZBMB.UZ "
SENDSMS_PATH = "/cgi-bin/sendsms"
TIMEOUT = 10


def sendsms_url():
    """.env da faqat host, .../cgi-bin yoki to'liq yo'l yozilishi mumkin."""
    url = settings.SMS_URL.strip().rstrip("?").rstrip("/")
    if url.endswith(SENDSMS_PATH):
        return url
    if url.endswith("/cgi-bin"):
        return f"{url}/sendsms"
    return url + SENDSMS_PATH


def local_number(phone):
    """"998901234567" → "901234567"."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits[-9:]


def send(phone, text):
    """phone — "998XXXXXXXXX". Muvaffaqiyatsiz bo'lsa IntegrationError/Unavailable."""
    number = local_number(phone)
    if is_mock():
        logger.info("[SMS mock] 998%s: %s", number, text)
        return

    if not (settings.SMS_URL and settings.SMS_LOGIN and settings.SMS_PASSWORD):
        raise IntegrationError("SMS gateway sozlanmagan (SMS_URL / SMS_LOGIN / SMS_PASSWORD)")

    prefix = number[:2]
    url = (
        f"{sendsms_url()}"
        f"?smsc={SMSC_BY_PREFIX.get(prefix, '')}"
        f"&username={quote(settings.SMS_LOGIN, safe='')}"
        f"&password={quote(settings.SMS_PASSWORD, safe='')}"
        f"&from={SENDER_BY_PREFIX.get(prefix, DEFAULT_SENDER)}"
        f"&to=998{number}"
        f"&text={quote(TEXT_PREFIX + text, safe='')}"
    )
    try:
        response = requests.get(url, timeout=TIMEOUT)
    except requests.RequestException as exc:
        # Xato matnida to'liq URL (parol bilan) bo'ladi — faqat turini yozamiz
        logger.error("SMS yuborilmadi | to=998%s | %s", number, type(exc).__name__)
        raise IntegrationUnavailable("SMS gateway javob bermadi") from None

    if response.status_code >= 500:
        logger.error("SMS gateway xatosi | to=998%s | %s", number, response.status_code)
        raise IntegrationUnavailable(f"SMS gateway {response.status_code}")
    if response.status_code >= 400:
        logger.error("SMS gateway rad etdi | to=998%s | %s %s", number, response.status_code,
                     response.text[:200])
        raise IntegrationError(f"SMS gateway {response.status_code}")
