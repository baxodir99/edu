"""Barcha xatolar bitta formatda (EduFlow spetsifikatsiyasi, 7-bo'lim):

    {"error": {"code": "LESSON_LOCKED", "message": "...", "details": {...}}}

- `code` — KATTA_HARF; servislar ichida snake_case yoziladi, javobda katta harfga o'tadi.
- `message` — o'zbekcha, frontend to'g'ridan-to'g'ri ko'rsatadi.
- `details` — har doim obyekt: forma xatolarida `fields`, ba'zan `retryAfter` va h.k.

docs/API.md dagi "Xato formati" bo'limi shu faylga tayanadi.
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404
from djangorestframework_camel_case.util import camelize
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(exceptions.APIException):
    """Biznes qoidasi xatosi: kod, matn va kerak bo'lsa maydonlar / qo'shimchalar.

    raise ApiError("invalid_code", "Kod noto'g'ri.", fields={"sms_code": ["..."]})
    """

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code, detail, *, status_code=None, fields=None, **extra):
        super().__init__(detail=detail, code=code)
        if status_code is not None:
            self.status_code = status_code
        self.fields = fields
        self.extra = extra


DEFAULT_MESSAGES = {
    "validation_error": "Ma'lumotlar noto'g'ri.",
    "not_authenticated": "Tizimga kiring.",
    "authentication_failed": "Tizimga kiring.",
    "permission_denied": "Bu amal uchun ruxsat yo'q.",
    "not_found": "Topilmadi.",
    "method_not_allowed": "Bu usul qo'llab-quvvatlanmaydi.",
    "throttled": "Juda ko'p so'rov. Birozdan keyin urinib ko'ring.",
}


def _first_code(detail):
    if isinstance(detail, list) and detail:
        return _first_code(detail[0])
    if isinstance(detail, dict) and detail:
        return _first_code(next(iter(detail.values())))
    return getattr(detail, "code", None)


def error_body(code, message, details=None):
    return {"error": {"code": str(code).upper(), "message": message, "details": details or {}}}


def exception_handler(exc, context):
    # Django'ning o'z xatolari (get_object_or_404 va h.k.) — DRF ko'rinishiga
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    details = {}
    if isinstance(exc, ApiError):
        code, message = exc.detail.code, str(exc.detail)
        if exc.fields:
            details["fields"] = camelize(exc.fields)
        details.update(camelize(exc.extra))
    elif isinstance(exc, exceptions.ValidationError):
        detail = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        fields = {k: [str(m) for m in (v if isinstance(v, list) else [v])] for k, v in detail.items()}
        non_field = fields.pop("non_field_errors", None)
        code = "validation_error"
        message = non_field[0] if non_field else DEFAULT_MESSAGES["validation_error"]
        if fields:
            details["fields"] = camelize(fields)
    else:
        code = _first_code(exc.detail) or getattr(exc, "default_code", "error")
        if code == "authentication_failed" and response.status_code == 401:
            code = "not_authenticated"
        message = DEFAULT_MESSAGES.get(code) or str(exc.detail)
        if isinstance(exc, exceptions.Throttled) and exc.wait:
            details["retryAfter"] = int(exc.wait) + 1

    # simplejwt: muddati o'tgan / soxta token
    if getattr(exc, "default_code", None) == "token_not_valid":
        code, message = "token_not_valid", "Sessiya muddati tugagan. Qaytadan kiring."

    return Response(error_body(code, message, details), status=response.status_code, headers=response.headers)
