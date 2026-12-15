"""Admin API umumiy qismi: ruxsat, ro'yxat (sahifalash), obyektni topish.

Har view `StaffView` dan: `resource` — ruxsatlar matritsasidagi bo'lim; amal HTTP usulidan
(GET → view, POST → create, PUT/PATCH → update, DELETE → delete) yoki `actions` lug'atidan
(masalan, `{"post": "update"}` — "tasdiqlash" yaratish emas, o'zgartirish).
"""
from django.core.exceptions import ValidationError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.staff.services import access
from apps.staff.services.auth import is_admin_token

METHOD_ACTIONS = {"GET": "view", "HEAD": "view", "OPTIONS": "view", "POST": "create",
                  "PUT": "update", "PATCH": "update", "DELETE": "delete"}
DEFAULT_LIMIT, MAX_LIMIT = 25, 100


class IsAdminStaff(BasePermission):
    """Faol xodim + admin panel tokeni (`scope: admin`). Talaba tokeni bilan — 403."""

    def has_permission(self, request, view):
        return access.is_staff(request.user) and is_admin_token(request.auth)


def view_action(view, request):
    return view.actions.get(request.method.lower()) or METHOD_ACTIONS.get(request.method, "view")


class HasPerm(BasePermission):
    def has_permission(self, request, view):
        resource = getattr(view, "resource", None)
        if resource is None:
            return True
        return access.has_perm(request.user, resource, view_action(view, request))


# Javoblar qo'lda yig'iladi (lug'at) — Swagger'da umumiy obyekt; shakli docs/API.md da.
@extend_schema(responses=OpenApiTypes.OBJECT)
class StaffView(APIView):
    permission_classes = [IsAdminStaff, HasPerm]
    resource = None
    actions = {}

    def scoped(self, queryset, field):
        """Guruhga bog'liq ro'yxatni shu view bo'limi va amali bo'yicha kesadi (`access.scope`):
        rol ruxsati — hamma guruh, mentorlik — o'z guruhlari."""
        return access.scope(queryset, self.request.user, field, self.resource, view_action(self, self.request))


@extend_schema(responses=OpenApiTypes.OBJECT)
class PublicView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


def not_found(message="Topilmadi."):
    return ApiError("not_found", message, status_code=status.HTTP_404_NOT_FOUND)


def get_or_404(queryset, pk, message="Topilmadi."):
    if not is_uuid(pk):
        raise not_found(message)
    try:
        return queryset.get(pk=pk)
    except (queryset.model.DoesNotExist, ValidationError):
        raise not_found(message) from None


def unprocessable(code, message, **extra):
    return ApiError(code, message, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, **extra)


def _int(value, default, low, high):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def page(request, queryset, serialize):
    """Spets (7-bo'lim): `{items, page, limit, total}`; `?page=1&limit=25`."""
    number = _int(request.query_params.get("page"), 1, 1, 10 ** 6)
    limit = _int(request.query_params.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
    total = queryset.count()
    rows = list(queryset[(number - 1) * limit: number * limit])
    return Response({"items": serialize(rows), "page": number, "limit": limit, "total": total})


def sort(request, queryset, allowed, default):
    """`?sort=-createdAt` — faqat ruxsat etilgan maydonlar (camelCase → model maydoni)."""
    value = request.query_params.get("sort") or ""
    field = allowed.get(value.lstrip("-"))
    if not field:
        return queryset.order_by(*default)
    return queryset.order_by(("-" if value.startswith("-") else "") + field)


def uuid_param(request, name):
    """Filtr qiymati UUID bo'lmasa — bo'sh natija (400 emas)."""
    value = request.query_params.get(name)
    if value is None or value == "":
        return None
    return value if is_uuid(value) else "00000000-0000-0000-0000-000000000000"


def person(user):
    if user is None:
        return None
    return {"id": user.pk, "name": user.full_name, "phone": user.phone}


def ref(obj, label="title"):
    return None if obj is None else {"id": obj.pk, label: getattr(obj, label)}


def validated(serializer_class, data, **kwargs):
    serializer = serializer_class(data=data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class CommentInput(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000)
