"""Barcha xatolar bitta formatda: {"detail", "code", "fields"} (+ ixtiyoriy qo'shimchalar).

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


def exception_handler(exc, context):
    # Django'ning o'z xatolari (get_object_or_404 va h.k.) — DRF ko'rinishiga
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    body = {"detail": None, "code": None, "fields": None}

    if isinstance(exc, ApiError):
        body.update(detail=str(exc.detail), code=exc.detail.code)
        if exc.fields:
            body["fields"] = camelize(exc.fields)
        body.update(camelize(exc.extra))
    elif isinstance(exc, exceptions.ValidationError):
        detail = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        fields = {k: [str(m) for m in (v if isinstance(v, list) else [v])] for k, v in detail.items()}
        non_field = fields.pop("non_field_errors", None)
        body["code"] = "validation_error"
        body["detail"] = non_field[0] if non_field else DEFAULT_MESSAGES["validation_error"]
        body["fields"] = camelize(fields) or None
    else:
        code = _first_code(exc.detail) or getattr(exc, "default_code", "error")
        if code == "authentication_failed" and response.status_code == 401:
            code = "not_authenticated"
        body["code"] = code
        body["detail"] = DEFAULT_MESSAGES.get(code) or str(exc.detail)
        if isinstance(exc, exceptions.Throttled) and exc.wait:
            body["retryAfter"] = int(exc.wait) + 1

    # simplejwt: muddati o'tgan / soxta token
    if getattr(exc, "default_code", None) == "token_not_valid":
        body.update(code="token_not_valid", detail="Sessiya muddati tugagan. Qaytadan kiring.")

    return Response(body, status=response.status_code, headers=response.headers)
