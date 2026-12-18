"""`manage.py check` serverda xavfli sozlamalarni ushlaydi."""
from django.conf import settings
from django.core.checks import Error, Warning, register


@register("integrations")
def mock_serverda(app_configs, **kwargs):
    if settings.DEBUG or getattr(settings, "TESTING", False):
        return []
    if settings.INTEGRATION_MODE == "real":
        return []
    return [
        Error(
            "INTEGRATION_MODE=mock, DEBUG=False: IIV va SMS haqiqiy emas.",
            hint="Serverda .env ga INTEGRATION_MODE=real yozing.",
            id="integrations.E001",
        )
    ]


@register("integrations")
def test_kodi_serverda(app_configs, **kwargs):
    if settings.DEBUG or getattr(settings, "TESTING", False):
        return []
    if not settings.VERIFICATION_TEST_CODE:
        return []
    return [
        Warning(
            "VERIFICATION_TEST_CODE berilgan, DEBUG=False: SMS kodi doim bir xil.",
            hint="Faqat test server uchun. Ishchi serverda .env dan olib tashlang.",
            id="integrations.W001",
        )
    ]


@register("integrations")
def billing_sozlanmagan(app_configs, **kwargs):
    if settings.INTEGRATION_MODE != "real" or getattr(settings, "TESTING", False):
        return []
    missing = [name for name in ("BILLING_URL", "BILLING_LOGIN", "BILLING_PASSWORD", "BILLING_SERVICE_ID",
                                 "BILLING_CHECK_TOKEN", "BILLING_WEBHOOK_TOKEN") if not getattr(settings, name)]
    if not missing:
        return []
    return [
        Warning(
            f"Billing sozlanmagan: {', '.join(missing)}. Invoice ochilmaydi yoki to'lov aniqlanmaydi.",
            hint="Qiymatlar registration .env idagi INVOICE_* / SERVICE_ID bilan bir xil.",
            id="integrations.W002",
        )
    ]


@register("integrations", deploy=True)
def server_sozlamalari(app_configs, **kwargs):
    """Faqat `check --deploy` da (serverga qo'yishdan oldin): ishlaydi, lekin xato natija beradigan sozlamalar."""
    found = []

    def warn(code, msg, hint):
        found.append(Warning(msg, hint=hint, id=f"integrations.{code}"))

    if not settings.BACKEND_URL:
        warn("W003", "BACKEND_URL bo'sh: sertifikat PDF idagi QR kod ishlamaydi.",
             "Backendning ochiq manzili, masalan https://api.example.uz (oxirida / siz).")
    if not settings.SITE_URL:
        warn("W004", "SITE_URL bo'sh: talabaga ketadigan SMS/email da sayt manzili chiqmaydi.",
             "Talaba saytining manzili, masalan https://example.uz.")
    if not settings.CORS_ALLOWED_ORIGINS:
        warn("W005", "CORS_ALLOWED_ORIGINS bo'sh: talaba sayti va admin panel brauzerdan API ga ulana olmaydi.",
             "Frontend manzillari vergul bilan, masalan https://example.uz,https://admin.example.uz.")
    if "locmem" in settings.CACHES["default"]["BACKEND"].lower():
        warn("W006", "Kesh locmem: har gunicorn worker o'zicha sanaydi (login/SMS limitlari, sozlamalar keshi).",
             "CACHE_URL=redis://127.0.0.1:6379/1 yoki filecache:///<papka>.")
    if settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"):
        warn("W007", "Baza SQLite: bir nechta worker bilan yozishda 'database is locked' bo'lishi mumkin.",
             "DATABASE_URL=postgres://... (PostgreSQL).")
    return found
