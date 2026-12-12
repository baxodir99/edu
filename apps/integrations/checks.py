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
