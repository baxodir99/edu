"""Talabalarni Excel'dan guruhga biriktirish (admin panel, 9e).

Qoidalar (foydalanuvchi, 2026-12-16):
- admin guruh yaratadi, keyin guruh ichida Excel yuklaydi; ustunlar registration profiliga o'xshash,
  shaxsiy ma'lumot Excel'dagidek olinadi (IIV'ga murojaat yo'q);
- biriktirilgan talaba TO'LOVSIZ, darhol o'qiydi (invoice yo'q; ariza tasdiqlangan + `paid_at`);
- telefon va JShShIR bor talabaniki bo'lsa — ma'lumoti o'zgarmaydi, faqat guruhga qo'shiladi;
- bo'sh o'rindan ko'p bo'lsa ham saqlanadi (joy to'lsa qabul odatdagidek yopiladi);
- xato qator bo'lsa HECH NARSA saqlanmaydi;
- yangi talabaga kirish ma'lumoti SMS va/yoki email bilan (`CANDIDATE_IMPORT_SMS` / `_EMAIL`).
"""
import io
import logging
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime

from django.conf import settings
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import CitizenProfile, Kind, User
from apps.common.exceptions import ApiError
from apps.integrations import sms
from apps.integrations.base import IntegrationError
from apps.learning.models import Enrollment
from apps.payments.services import invoices

from ..models import ACTIVE_STATUSES, Application, ApplicationStatus

logger = logging.getLogger(__name__)

MAX_ROWS = 1000
HEADERS = ["Telefon", "JShShIR", "Pasport", "Familiya", "Ism", "Otasining ismi", "Tug'ilgan sana", "Jinsi",
           "Tug'ilgan joyi", "Pasport bergan idora", "Pasport amal qilish muddati", "Email"]
REQUIRED = ("Telefon", "JShShIR", "Pasport", "Familiya", "Ism")
SEX = {"1": "1", "e": "1", "erkak": "1", "m": "1", "male": "1",
       "2": "2", "a": "2", "ayol": "2", "f": "2", "female": "2"}
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CANCEL_REASON = "Excel orqali guruhga biriktirildi (to'lovsiz)."


def invalid(message, field_name="file"):
    return ApiError("validation_error", message, status_code=status.HTTP_400_BAD_REQUEST,
                    fields={field_name: [message]})


# ── shablon va o'qish ──

def template():
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active                 # birinchi varaq o'qiladi — unda faqat sarlavha (namuna yuklanib ketmasin)
    sheet.title = "Talabalar"
    sample = book.create_sheet("Namuna")
    for page in (sheet, sample):
        page.append(HEADERS)
        for cell in page[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABCDEFGHIJKL", (15, 17, 12, 16, 14, 18, 14, 8, 20, 24, 16, 24)):
            page.column_dimensions[column].width = width
    sample.append(["998901234567", "30101900000017", "AB1234567", "Aliyev", "Vali", "Karimovich", "01.01.1990",
                   "erkak", "Toshkent shahri", "Yunusobod tumani IIB", "01.01.2030", "vali@example.uz"])
    sample.append([])
    for line in ("Talabalarni \"Talabalar\" varag'iga yozing — shu varaq o'qiladi.",
                 f"Majburiy: {', '.join(REQUIRED)}. Sana — KK.OO.YYYY, jinsi — erkak/ayol.",
                 "Yangi talabaga login va parol SMS/emailda boradi; bor talaba faqat guruhga qo'shiladi."):
        sample.append([line])
    book.active = 0
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():   # Excel raqamni 9.98901234567E11 qilib saqlaydi
        value = int(value)
    return str(value).strip()


def _date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError


def _phone(value):
    digits = re.sub(r"\D", "", value)
    if len(digits) == 9:
        digits = "998" + digits
    return digits if re.fullmatch(r"998\d{9}", digits) else None


def _row(values):
    """Bitta qator → (ma'lumot, xato matni)."""
    cells = dict(zip(HEADERS, values))
    missing = [name for name in REQUIRED if not _text(cells[name])]
    if missing:
        return None, f"to'ldirilmagan: {', '.join(missing)}"
    phone = _phone(_text(cells["Telefon"]))
    if not phone:
        return None, "telefon noto'g'ri (998XXXXXXXXX)"
    pinfl = re.sub(r"\D", "", _text(cells["JShShIR"]))
    if len(pinfl) != 14:
        return None, "JShShIR 14 ta raqam bo'lishi kerak"
    passport = re.sub(r"\s", "", _text(cells["Pasport"])).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{7}", passport):
        return None, "pasport AB1234567 ko'rinishida bo'lishi kerak"
    sex = _text(cells["Jinsi"]).lower()
    if sex and sex not in SEX:
        return None, "jinsi: erkak yoki ayol"
    try:
        birth_date, expires = _date(cells["Tug'ilgan sana"]), _date(cells["Pasport amal qilish muddati"])
    except ValueError:
        return None, "sana KK.OO.YYYY ko'rinishida bo'lishi kerak"
    email = _text(cells["Email"]).lower()
    if email:
        try:
            validate_email(email)
        except ValidationError:
            return None, "email noto'g'ri"
    return {
        "phone": phone, "email": email, "pinfl": pinfl, "passport_series": passport[:2],
        "passport_number": passport[2:], "last_name": _text(cells["Familiya"])[:100],
        "first_name": _text(cells["Ism"])[:100], "middle_name": _text(cells["Otasining ismi"])[:100],
        "birth_date": birth_date, "sex": SEX.get(sex, ""), "birth_place": _text(cells["Tug'ilgan joyi"])[:255],
        "passport_issued_by": _text(cells["Pasport bergan idora"])[:255], "passport_expires": expires,
    }, None


def parse(content):
    """Excel → qatorlar. `(rows, errors)`; `errors` — `[{row, message}]`."""
    from openpyxl import load_workbook

    try:
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
    except Exception:  # noqa: BLE001 — xlsx emas yoki buzilgan
        raise invalid("Excel fayl o'qilmadi (.xlsx kerak).") from None
    rows, errors, seen = [], [], {}
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        values = (list(values) + [None] * len(HEADERS))[:len(HEADERS)]
        if not any(_text(v) for v in values):
            continue
        if len(rows) + len(errors) >= MAX_ROWS:
            raise invalid(f"Bir faylda ko'pi bilan {MAX_ROWS} ta talaba.")
        data, problem = _row(values)
        if data:
            for key, label in (("phone", "telefon"), ("pinfl", "JShShIR")):
                if (data[key], key) in seen:
                    problem = f"{label} {seen[(data[key], key)]}-qatorda ham bor"
                    break
            else:
                seen[(data["phone"], "phone")] = seen[(data["pinfl"], "pinfl")] = number
        if problem:
            errors.append({"row": number, "message": problem})
            continue
        rows.append({**data, "row": number})
    if not rows and not errors:
        errors.append({"row": None, "message": "Faylda talaba yo'q."})
    return rows, errors


# ── bazaga solishtirish ──

@dataclass
class Plan:
    """Tekshiruv natijasi: kim yangi, kim bor, kim allaqachon shu guruhda."""
    new: list = field(default_factory=list)
    existing: list = field(default_factory=list)      # (row, user)
    already: list = field(default_factory=list)       # (row, user)
    errors: list = field(default_factory=list)

    def summary(self):
        return {"new": len(self.new), "existing": len(self.existing), "already": len(self.already)}


def plan(group, rows):
    users = {u.phone: u for u in User.objects.filter(phone__in=[r["phone"] for r in rows])
             .select_related("citizen")}
    citizens = {c.pinfl: c for c in CitizenProfile.objects.filter(pinfl__in=[r["pinfl"] for r in rows])
                .select_related("user")}
    result = Plan()
    for row in rows:
        user, citizen = users.get(row["phone"]), citizens.get(row["pinfl"])
        problem = None
        if user and user.kind != Kind.CANDIDATE:
            problem = "bu telefon xodimniki"
        elif user and (citizen is None or citizen.user_id != user.pk):
            problem = "telefon saytda boshqa JShShIR bilan ro'yxatdan o'tgan"
        elif citizen and not user:
            problem = "JShShIR saytda boshqa telefon bilan ro'yxatdan o'tgan"
        if problem:
            result.errors.append({"row": row["row"], "message": problem})
            continue
        if not user:
            result.new.append(row)
            continue
        problem = _enrollment_problem(group, user)
        if problem == "already":
            result.already.append((row, user))
        elif problem:
            result.errors.append({"row": row["row"], "message": problem})
        else:
            result.existing.append((row, user))
    return result


def _enrollment_problem(group, user):
    enrollments = Enrollment.objects.filter(user=user, course=group.course)
    if enrollments.filter(group=group).exists():
        return "already"
    if enrollments.exists():
        return "bu kursda boshqa guruhda o'qigan yoki o'qiyapti"
    if Application.objects.filter(candidate=user, group__course=group.course, status__in=ACTIVE_STATUSES) \
            .exclude(group=group).exists():
        return "bu kursning boshqa guruhiga faol arizasi bor (avval uni rad eting)"
    return None


# ── saqlash ──

def _password():
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(10))


def _create_user(row):
    user = User(phone=row["phone"], email=row["email"], kind=Kind.CANDIDATE,
                full_name=" ".join(p for p in (row["last_name"], row["first_name"], row["middle_name"]) if p))
    password = _password()
    user.set_password(password)
    user.save()
    CitizenProfile.objects.create(user=user, **{key: row[key] for key in (
        "pinfl", "passport_series", "passport_number", "last_name", "first_name", "middle_name", "birth_date",
        "sex", "birth_place", "passport_issued_by", "passport_expires")})
    return user, password


def _attach(group, user, actor, now):
    """Faol ariza bo'lsa — tasdiqlab to'langan qiladi (invoice bekor), bo'lmasa yangisi. Keyin o'qish."""
    application = Application.objects.filter(candidate=user, group=group, status__in=ACTIVE_STATUSES).first()
    if application is None:
        application = Application(candidate=user, group=group)
    else:
        invoices.cancel_pending(application, CANCEL_REASON)
    application.status = ApplicationStatus.APPROVED
    application.approved_at = application.approved_at or now
    application.reviewed_by, application.reviewed_at, application.paid_at = actor, now, now
    application.save()
    Enrollment.objects.get_or_create(user=user, course=group.course, group=group)


def apply(group, result, actor):
    """Saqlaydi. Qaytaradi: yangi talabalar uchun `[(user, parol)]` (xabar yuborish uchun)."""
    now = timezone.now()
    created = []
    with transaction.atomic():
        for row in result.new:
            user, password = _create_user(row)
            created.append((user, password))
            _attach(group, user, actor, now)
        for _, user in result.existing:
            _attach(group, user, actor, now)
        group.refresh_from_db()
        if group.paid_count >= group.capacity:
            invoices.close_group(group, invoices.REASON_FULL)
    return created


# ── xabar ──

def message(user, password, group):
    site = f" {settings.SITE_URL}" if settings.SITE_URL else ""
    return (f"Siz \"{group.course.title}\" kursiga qo'shildingiz.{site} Login: {user.phone}, parol: {password}. "
            f"Kirgach parolni almashtiring.")


def notify(created, group):
    """`.env`: CANDIDATE_IMPORT_SMS / CANDIDATE_IMPORT_EMAIL. Xato bo'lsa sanaladi, import bekor bo'lmaydi."""
    sent = {"sms": 0, "email": 0, "failed": 0}
    for user, password in created:
        text = message(user, password, group)
        if settings.CANDIDATE_IMPORT_SMS:
            try:
                sms.send(user.phone, text)
                sent["sms"] += 1
            except IntegrationError:
                sent["failed"] += 1
        if settings.CANDIDATE_IMPORT_EMAIL and user.email:
            try:
                send_mail("Kursga qo'shildingiz", text, None, [user.email])
                sent["email"] += 1
            except Exception as exc:   # noqa: BLE001 — pochta xizmati xatosining turi har xil
                logger.warning("Import xati yuborilmadi | %s", type(exc).__name__)
                sent["failed"] += 1
    return sent
