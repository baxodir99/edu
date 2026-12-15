"""Muhokamalar (guruh chati) — mentor va admin.

Ruxsat: "discussions" bo'limi (rol — hamma guruh) yoki guruh mentori (o'z guruhlari: ko'rish, yozish,
mahkamlash/yashirish, shikoyatni rad etish). O'chirish (`delete`) — faqat rol bilan.
Xodim xabari talabaga "Mentor" belgisi bilan ko'rinadi.
"""
from django.db.models import Exists, F, Max, OuterRef, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.accounts.models import Kind
from apps.admissions.models import CourseGroup
from apps.discussions.api.bodies import message_body
from apps.discussions.models import Message, MessageReport, ReportStatus
from apps.discussions.services import chat as service
from apps.staff.services import audit

from .common import StaffView, get_or_404, page, person, ref, sort, uuid_param, validated

TAG = ["admin: muhokamalar"]
MAX_LIMIT = 100


def _group(view, pk):
    return get_or_404(view.scoped(CourseGroup.objects.select_related("course"), "pk"), pk, "Guruh topilmadi.")


def _message(view, pk):
    qs = view.scoped(Message.objects.filter(deleted_at__isnull=True).select_related("chat__group", "author"),
                     "chat__group")
    return get_or_404(qs, pk, "Xabar topilmadi.")


def _report_body(item):
    return {"id": item.pk, "reporter": person(item.reporter), "reason": item.reason, "comment": item.comment,
            "status": item.status, "created_at": item.created_at, "resolved_by": person(item.resolved_by),
            "resolved_at": item.resolved_at}


def staff_message_body(message, user):
    reports = [_report_body(r) for r in message.reports.all() if r.status == ReportStatus.OPEN]
    body = message_body(message, user, iso=True)
    return {**body, "hidden": message.hidden_at is not None, "hidden_by": person(message.hidden_by),
            "author_phone": message.author.phone, "reports": reports,
            "answered": None if body["mentor"] or message.reply_to_id else getattr(message, "answered", None)}


def _annotate_answered(qs):
    staff_reply = Message.objects.filter(reply_to=OuterRef("pk"), author__kind=Kind.STAFF, deleted_at__isnull=True)
    return qs.annotate(answered=Exists(staff_reply))


def chat_stats(chat):
    messages = chat.messages.filter(deleted_at__isnull=True)
    return {
        "messages": messages.count(),
        "unanswered": service.unanswered(messages).count(),
        "open_reports": MessageReport.objects.filter(message__chat=chat, message__deleted_at__isnull=True,
                                                     status=ReportStatus.OPEN).count(),
        "last_message_at": messages.aggregate(last=Max("created_at"))["last"],
    }


def chat_body(group, chat):
    return {"group": ref(group), "course": ref(group.course), "starts_on": group.starts_on, "ends_on": group.ends_on,
            "closed": chat.is_closed, "closed_at": chat.closed_at, "closed_by": person(chat.closed_by),
            **chat_stats(chat)}


class DiscussionListView(StaffView):
    resource = "discussions"

    @extend_schema(parameters=[OpenApiParameter("courseId"), OpenApiParameter("q", description="guruh yoki kurs"),
                               OpenApiParameter("state", description="open | closed"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Guruh chatlari (javobsiz va shikoyatlar soni bilan)",
                   operation_id="admin_discussions_list")
    def get(self, request):
        qs = self.scoped(CourseGroup.objects.select_related("course", "chat__closed_by"), "pk")
        params = request.query_params
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(course_id=course)
        if (q := (params.get("q") or "").strip()):
            qs = qs.filter(Q(title__icontains=q) | Q(course__title__icontains=q))
        if params.get("state") == "closed":
            qs = qs.filter(chat__closed_at__isnull=False)
        elif params.get("state") == "open":
            qs = qs.filter(Q(chat__isnull=True) | Q(chat__closed_at__isnull=True))
        # oxirgi xabari yangi chatlar birinchi, xabarsizlar oxirida (SQLite/PostgreSQL'da NULL tartibi har xil)
        qs = qs.annotate(last=Max("chat__messages__created_at")).order_by(F("last").desc(nulls_last=True),
                                                                          "-starts_on")

        def serialize(rows):
            return [chat_body(group, service.chat_of(group)) for group in rows]

        return page(request, qs, serialize)


FILTER = OpenApiParameter("filter", description="all | unanswered (javobsiz) | reported (shikoyat) | hidden")
CURSOR = [OpenApiParameter("before"), OpenApiParameter("after"), OpenApiParameter("limit", int)]


class StaffPostInput(serializers.Serializer):
    text = serializers.CharField(max_length=4000, allow_blank=True, trim_whitespace=False)
    reply_to_id = serializers.UUIDField(required=False, allow_null=True)


def _cursor(chat, value):
    if not value:
        return None
    return get_or_404(chat.messages.all(), value, "Kursor noto'g'ri.")


class DiscussionDetailView(StaffView):
    resource = "discussions"

    @extend_schema(tags=TAG, summary="Guruh chati: holat, sonlar, mahkamlanganlar")
    def get(self, request, pk):
        group = _group(self, pk)
        chat = service.chat_of(group)
        pinned = (service.visible_messages(chat, staff=True).filter(pinned_at__isnull=False)
                  .prefetch_related("reports__reporter").order_by("-pinned_at"))
        return Response({**chat_body(group, chat),
                         "pinned": [staff_message_body(m, request.user) for m in pinned]})


class DiscussionMessagesView(StaffView):
    resource = "discussions"

    @extend_schema(parameters=[FILTER, *CURSOR], tags=TAG, summary="Xabarlar (eskidan yangiga), yashirilganlar ham")
    def get(self, request, pk):
        group = _group(self, pk)
        chat = service.chat_of(group)
        qs = service.visible_messages(chat, staff=True).select_related("hidden_by")
        kind = request.query_params.get("filter")
        if kind == "unanswered":
            qs = service.unanswered(qs)
        elif kind == "reported":
            qs = qs.filter(reports__status=ReportStatus.OPEN).distinct()
        elif kind == "hidden":
            qs = qs.filter(hidden_at__isnull=False)
        qs = _annotate_answered(qs).prefetch_related("reports__reporter", "reports__resolved_by")
        try:
            limit = max(1, min(MAX_LIMIT, int(request.query_params.get("limit", 50))))
        except ValueError:
            limit = 50
        rows, has_more = service.page_by_cursor(qs, before=_cursor(chat, request.query_params.get("before")),
                                                after=_cursor(chat, request.query_params.get("after")), limit=limit)
        return Response({"items": [staff_message_body(m, request.user) for m in rows], "has_more": has_more})

    @extend_schema(request=StaffPostInput, tags=TAG, summary="Mentor sifatida yozish (javob — `replyToId`)")
    def post(self, request, pk):
        group = _group(self, pk)
        data = validated(StaffPostInput, request.data)
        message = service.post(service.chat_of(group), request.user, data["text"], data.get("reply_to_id"))
        return Response(staff_message_body(message, request.user), status=status.HTTP_201_CREATED)


class CloseView(StaffView):
    resource = "discussions"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=None, tags=TAG, summary="Chatni yopish (o'qiladi, yozilmaydi)",
                   description="10-bosqichda guruhga sertifikat berilganda avtomatik yopiladi.")
    def post(self, request, pk):
        group = _group(self, pk)
        chat = service.chat_of(group)
        if service.close(chat, request.user):
            audit.record(request, "discussion.close", f"Muhokamani yopdi: {group.title}", chat)
        return Response(chat_body(group, chat))

    @extend_schema(request=None, tags=TAG, summary="Chatni qayta ochish")
    def delete(self, request, pk):
        group = _group(self, pk)
        chat = service.chat_of(group)
        if service.reopen(chat):
            audit.record(request, "discussion.reopen", f"Muhokamani qayta ochdi: {group.title}", chat)
        return Response(chat_body(group, chat))


def _toggle(view, request, pk, setter, on, action, summary):
    message = _message(view, pk)
    if setter(message, request.user, on):
        audit.record(request, action, f"{summary}: {message.author.full_name} — {message.text[:60]}", message)
    message = _annotate_answered(Message.objects.filter(pk=message.pk)).select_related(
        "author", "reply_to__author", "hidden_by").get()
    return Response(staff_message_body(message, request.user))


class PinView(StaffView):
    resource = "discussions"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=None, tags=TAG, summary="Mahkamlash")
    def post(self, request, pk):
        return _toggle(self, request, pk, service.set_pinned, True, "discussion.pin", "Xabarni mahkamladi")

    @extend_schema(request=None, tags=TAG, summary="Mahkamlashni olish")
    def delete(self, request, pk):
        return _toggle(self, request, pk, service.set_pinned, False, "discussion.unpin", "Mahkamlashni oldi")


class HideView(StaffView):
    resource = "discussions"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=None, tags=TAG, summary="Yashirish (talabalarga ko'rinmaydi; ochiq shikoyatlar yopiladi)")
    def post(self, request, pk):
        return _toggle(self, request, pk, service.set_hidden, True, "discussion.hide", "Xabarni yashirdi")

    @extend_schema(request=None, tags=TAG, summary="Qayta ko'rsatish")
    def delete(self, request, pk):
        return _toggle(self, request, pk, service.set_hidden, False, "discussion.unhide", "Xabarni qayta ko'rsatdi")


class MessageDeleteView(StaffView):
    resource = "discussions"

    @extend_schema(tags=TAG, summary="Xabarni o'chirish (`discussions.delete`; ochiq shikoyatlar yopiladi)",
                   responses={204: None})
    def delete(self, request, pk):
        message = _message(self, pk)
        service.soft_delete(message, request.user)
        audit.record(request, "discussion.delete", f"Xabarni o'chirdi: {message.author.full_name} — "
                                                    f"{message.text[:60]}", message)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportListView(StaffView):
    resource = "discussions"

    @extend_schema(parameters=[OpenApiParameter("status", description="open (standart) | accepted | rejected | all"),
                               OpenApiParameter("groupId"), OpenApiParameter("page", int),
                               OpenApiParameter("limit", int)],
                   tags=TAG, summary="Shikoyatlar", operation_id="admin_discussion_reports_list")
    def get(self, request):
        qs = self.scoped(MessageReport.objects.select_related(
            "reporter", "resolved_by", "message__author", "message__chat__group", "message__reply_to__author"),
            "message__chat__group")
        state = request.query_params.get("status") or ReportStatus.OPEN
        if state != "all":
            qs = qs.filter(status=state)
        if (group := uuid_param(request, "groupId")):
            qs = qs.filter(message__chat__group_id=group)
        qs = sort(request, qs, {"createdAt": "created_at"}, ("-created_at",))
        return page(request, qs, lambda rows: [{
            **_report_body(item), "group": ref(item.message.chat.group),
            "message": {**message_body(item.message, request.user, iso=True),
                        "hidden": item.message.hidden_at is not None,
                        "deleted": item.message.deleted_at is not None},
        } for item in rows])


class ReportRejectView(StaffView):
    resource = "discussions"
    actions = {"post": "update"}

    @extend_schema(request=None, tags=TAG, summary="Shikoyatni rad etish (xabar qoladi)")
    def post(self, request, pk):
        qs = self.scoped(MessageReport.objects.select_related("message__author", "reporter", "resolved_by"),
                         "message__chat__group")
        item = get_or_404(qs, pk, "Shikoyat topilmadi.")
        service.reject_report(item, request.user)
        audit.record(request, "discussion.report_reject", f"Shikoyatni rad etdi: {item.message.text[:60]}", item)
        return Response(_report_body(item))

