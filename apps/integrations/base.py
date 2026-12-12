from django.conf import settings


class IntegrationError(Exception):
    """Tashqi tizim so'rovni rad etdi yoki noto'g'ri sozlangan."""


class IntegrationUnavailable(IntegrationError):
    """Tashqi tizim javob bermadi (tarmoq, timeout, 5xx) — keyinroq urinish mumkin."""


def is_mock():
    return settings.INTEGRATION_MODE != "real"
