"""Talaba: bildirishnomalar ro'yxati va "o'qildi" belgisi."""
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError

from ..models import Notification

TAG = ["bildirishnomalar"]
DEFAULT_LIMIT, MAX_LIMIT = 20, 100


def body(note):
    return {"id": note.pk, "kind": note.kind, "title": note.title, "body": note.body, "data": note.data,
            "read": note.read_at is not None, "read_at": note.read_at, "created_at": note.created_at}


def _int(value, default, low, high):
    try:
        return min(max(int(value), low), high)
    except (TypeError, ValueError):
        return default


class ReadInput(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=500)
    all = serializers.BooleanField(default=False, help_text="Hammasini o'qildi qilish.")


class NotificationsView(APIView):
    @extend_schema(tags=TAG, responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("unread", description="true — faqat o'qilmaganlar"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   summary="Bildirishnomalarim (yangilari birinchi) + o'qilmaganlar soni")
    def get(self, request):
        mine = Notification.objects.filter(user=request.user)
        qs = mine.filter(read_at__isnull=True) if request.query_params.get("unread") == "true" else mine
        number = _int(request.query_params.get("page"), 1, 1, 10 ** 6)
        limit = _int(request.query_params.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
        rows = qs[(number - 1) * limit: number * limit]
        return Response({"unread": mine.filter(read_at__isnull=True).count(), "items": [body(n) for n in rows],
                         "page": number, "limit": limit, "total": qs.count()})

    @extend_schema(tags=TAG, request=ReadInput, responses=OpenApiTypes.OBJECT,
                   summary="O'qildi: `{ids: [...]}` yoki `{all: true}` → o'qilmaganlar soni")
    def patch(self, request):
        data = ReadInput(data=request.data)
        data.is_valid(raise_exception=True)
        ids, everything = data.validated_data.get("ids"), data.validated_data["all"]
        if not ids and not everything:
            raise ApiError("validation_error", "Ma'lumotlar noto'g'ri.", status_code=status.HTTP_400_BAD_REQUEST,
                           fields={"ids": ["Bildirishnomalarni tanlang yoki `all: true` yuboring."]})
        unread = Notification.objects.filter(user=request.user, read_at__isnull=True)
        (unread if everything else unread.filter(pk__in=ids)).update(read_at=timezone.now())
        return Response({"unread": unread.count()})
