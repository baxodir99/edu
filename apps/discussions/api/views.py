"""Talaba uchun guruh chati (`/api/v1`). Faqat o'sha guruhda o'qiyotgan talaba ko'radi va yozadi."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.learning.models import Enrollment

from ..models import Message, ReportReason
from ..services import chat as service
from .bodies import message_body

TAG = ["muhokama"]
MAX_LIMIT = 100


def _not_found(message):
    return ApiError("not_found", message, status_code=status.HTTP_404_NOT_FOUND)


def _enrollment(user, group_id):
    enrollment = None
    if is_uuid(group_id):
        enrollment = (Enrollment.objects.filter(user=user, group_id=group_id).select_related("group").first())
    if enrollment is None:
        raise _not_found("Siz bu guruhda o'qimaysiz.")
    return enrollment


def _message(user, message_id):
    message = None
    if is_uuid(message_id):
        message = (Message.objects.filter(pk=message_id, deleted_at__isnull=True, hidden_at__isnull=True)
                   .select_related("chat", "author").first())
    if message is None or not Enrollment.objects.filter(user=user, group_id=message.chat.group_id).exists():
        raise _not_found("Xabar topilmadi.")
    return message


def _cursor(chat, value):
    if not value:
        return None
    found = chat.messages.filter(pk=value).first() if is_uuid(value) else None
    if found is None:
        raise ApiError("validation_error", "Kursor noto'g'ri.", status_code=status.HTTP_400_BAD_REQUEST)
    return found


def _limit(value, default=50):
    try:
        return max(1, min(MAX_LIMIT, int(value)))
    except (TypeError, ValueError):
        return default


@extend_schema(responses=OpenApiTypes.OBJECT)
class ChatView(APIView):
    @extend_schema(tags=TAG, summary="Guruh chati: holat va mahkamlangan xabarlar")
    def get(self, request, group_id):
        enrollment = _enrollment(request.user, group_id)
        chat = service.chat_of(enrollment.group)
        visible = service.visible_messages(chat, staff=False)
        pinned = visible.filter(pinned_at__isnull=False).order_by("-pinned_at")
        return Response({
            "group_id": enrollment.group_id, "title": enrollment.group.title,
            "closed": chat.is_closed, "can_write": not chat.is_closed,
            "pinned": [message_body(m, request.user) for m in pinned],
            "total": visible.count(),
        })


class PostInput(serializers.Serializer):
    text = serializers.CharField(max_length=4000, allow_blank=True, trim_whitespace=False)
    reply_to_id = serializers.UUIDField(required=False, allow_null=True)


CURSOR = [OpenApiParameter("before", description="Shu xabar id'sidan eskilari (yuqoriga varaqlash)"),
          OpenApiParameter("after", description="Shu xabar id'sidan yangilari (yangi xabarlarni so'rash)"),
          OpenApiParameter("limit", int, description=f"≤{MAX_LIMIT}, standart 50")]


@extend_schema(responses=OpenApiTypes.OBJECT)
class MessagesView(APIView):
    @extend_schema(parameters=CURSOR, tags=TAG, summary="Xabarlar (eskidan yangiga)")
    def get(self, request, group_id):
        enrollment = _enrollment(request.user, group_id)
        chat = service.chat_of(enrollment.group)
        params = request.query_params
        rows, has_more = service.page_by_cursor(
            service.visible_messages(chat, staff=False), before=_cursor(chat, params.get("before")),
            after=_cursor(chat, params.get("after")), limit=_limit(params.get("limit")))
        return Response({"items": [message_body(m, request.user) for m in rows], "has_more": has_more})

    @extend_schema(request=PostInput, tags=TAG, summary="Xabar yozish (javob — `replyToId`)")
    def post(self, request, group_id):
        enrollment = _enrollment(request.user, group_id)
        data = PostInput(data=request.data)
        data.is_valid(raise_exception=True)
        message = service.post(service.chat_of(enrollment.group), request.user, data.validated_data["text"],
                               data.validated_data.get("reply_to_id"))
        return Response(message_body(message, request.user), status=status.HTTP_201_CREATED)


@extend_schema(responses=OpenApiTypes.OBJECT)
class MessageView(APIView):
    @extend_schema(tags=TAG, summary="O'z xabarini o'chirish", responses={204: None})
    def delete(self, request, message_id):
        service.delete_own(_message(request.user, message_id), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportInput(serializers.Serializer):
    reason = serializers.ChoiceField(choices=ReportReason.choices)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True)


@extend_schema(responses=OpenApiTypes.OBJECT)
class ReportView(APIView):
    @extend_schema(request=ReportInput, tags=TAG, summary="Xabarga shikoyat", responses={201: None})
    def post(self, request, message_id):
        message = _message(request.user, message_id)
        data = ReportInput(data=request.data)
        data.is_valid(raise_exception=True)
        service.report(message, request.user, data.validated_data["reason"], data.validated_data.get("comment", ""))
        return Response(status=status.HTTP_201_CREATED)
