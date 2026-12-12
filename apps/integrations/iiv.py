"""IIV: shaxsni JShShIR + pasport bo'yicha aniqlash.

Manba registration bilan bir xil (`registration/backend/apps/users/services/
personalization.py`): GET {IIV_URL}?imie=<jshshir>&ps=<AA1234567>
→ {"status": 1, "data": {...}}; status != 1 — topilmadi yoki mos emas.

Mock rejim (INTEGRATION_MODE=mock):
- pasport seriyasi "XX" — topilmadi;
- pasport seriyasi "ZZ" — IIV ishlamayapti (503);
- qolganlari — to'qima shaxs.
"""
import logging
from dataclasses import dataclass
from datetime import date

import requests
from django.conf import settings

from .base import IntegrationError, IntegrationUnavailable, is_mock

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Citizen:
    pinfl: str
    passport_series: str
    passport_number: str
    last_name: str
    first_name: str
    middle_name: str
    birth_date: date | None
    sex: str
    birth_place: str
    passport_issued_by: str
    passport_expires: date | None

    @property
    def full_name(self):
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)


class CitizenNotFound(IntegrationError):
    """JShShIR va pasport mos emas yoki bazada yo'q."""


def _date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _from_payload(data):
    number = str(data.get("ps_num") or "")
    return Citizen(
        pinfl=str(data.get("pnfl") or ""),
        passport_series=str(data.get("ps_ser") or "").upper(),
        passport_number=number.zfill(7) if number else "",
        last_name=data.get("sname") or "",
        first_name=data.get("fname") or "",
        middle_name=data.get("mname") or "",
        birth_date=_date(data.get("birth_date")),
        sex=str(data.get("sex") or ""),
        birth_place=data.get("birth_place") or "",
        passport_issued_by=data.get("doc_give_place") or "",
        passport_expires=_date(data.get("matches_date_end_document")),
    )


def _mock(pinfl, passport):
    series = passport[:2]
    if series == "XX":
        raise CitizenNotFound("mock: topilmadi")
    if series == "ZZ":
        raise IntegrationUnavailable("mock: IIV ishlamayapti")
    return Citizen(
        pinfl=pinfl,
        passport_series=series,
        passport_number=passport[2:],
        last_name="SINOVOV",
        first_name="SINOV",
        middle_name=f"{pinfl[-4:]} O'G'LI",
        birth_date=date(1990, 1, 1),
        sex="1",
        birth_place="TOSHKENT SHAHRI",
        passport_issued_by="TOSHKENT SHAHAR IIB",
        passport_expires=date(2030, 1, 1),
    )


def lookup(pinfl, passport):
    """Citizen qaytaradi. passport — "AA1234567" (bo'sh joysiz, katta harf)."""
    if is_mock():
        return _mock(pinfl, passport)

    if not settings.IIV_URL:
        raise IntegrationError("IIV_URL sozlanmagan")
    try:
        response = requests.get(
            settings.IIV_URL,
            params={"imie": pinfl, "ps": passport},
            timeout=settings.IIV_TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.warning("IIV javob bermadi: %s", type(exc).__name__)
        raise IntegrationUnavailable("IIV javob bermadi") from None

    if response.status_code >= 500:
        logger.warning("IIV xatosi: %s", response.status_code)
        raise IntegrationUnavailable(f"IIV {response.status_code}")
    if response.status_code >= 400:
        raise IntegrationError(f"IIV {response.status_code}")

    try:
        body = response.json()
    except ValueError:
        raise IntegrationUnavailable("IIV javobi JSON emas") from None

    if body.get("status") != 1 or not isinstance(body.get("data"), dict):
        raise CitizenNotFound("topilmadi")
    citizen = _from_payload(body["data"])
    if citizen.pinfl != pinfl:
        raise CitizenNotFound("JShShIR mos emas")
    return citizen
