"""Jonli darslar (guruhdagi seanslar) va qatnashuv — mentor/admin.

- Seans qatorlari avtomatik (`learning/signals.py`); bu yerda vaqt, havola, yozuv qo'yiladi.
- "O'tkazildi" → guruhdagi hamma uchun dars o'tilgan, zanjir davom etadi (6-bosqich qarori).
- Qatnashuv (8-bosqich shu yerda, 2026-12-15): talabaning zanjirini to'smaydi. Dizayn bo'yicha qatnashuv
  saqlangach dars yakunlanadi — "O'tkazildi" hali bosilmagan bo'lsa avtomatik qo'yiladi.
Ruxsat: "live" bo'limi (rol — hamma guruh) yoki guruh mentori (o'z guruhlari).
"""
from datetime import datetime, time

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.learning.models import Attendance, Enrollment, LiveSession
from apps.learning.services import live as service
from apps.staff.services import audit

from .common import StaffView, get_or_404, page, person, ref, unprocessable, uuid_param, validated

TAG = ["admin: jonli darslar"]


def sessions_queryset(view):
    return view.scoped(LiveSession.objects.select_related("group__course", "lesson__module", "held_by"), "group")


def session_body(session):
    zoom = getattr(session.lesson, "zoom", None)
    return {
        "id": session.pk, "group": ref(session.group),
        "lesson": {"id": session.lesson_id, "title": session.lesson.title,
                   "module_order": session.lesson.module.order,
                   "duration_min": zoom.duration_min if zoom else session.lesson.duration_min},
        "starts_at": session.starts_at, "join_url": session.join_url or None,
        "recording_url": session.recording_url or None,
        "held": session.is_held, "held_at": session.held_at, "held_by": person(session.held_by),
    }


def _day(value, end=False):
    day = parse_date(value or "")
    if day is None:
        return None
    return timezone.make_aware(datetime.combine(day, time.max if end else time.min))


FILTERS = [
    OpenApiParameter("groupId"), OpenApiParameter("from", description="YYYY-MM-DD"),
    OpenApiParameter("to", description="YYYY-MM-DD"), OpenApiParameter("held", description="true | false"),
    OpenApiParameter("page", int), OpenApiParameter("limit", int),
]


class SessionListView(StaffView):
    resource = "live"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Zoom darslar", operation_id="admin_live_sessions_list")
    def get(self, request):
        qs, params = sessions_queryset(self), request.query_params
        if (group := uuid_param(request, "groupId")):
            qs = qs.filter(group_id=group)
        if (start := _day(params.get("from"))):
            qs = qs.filter(starts_at__gte=start)
        if (end := _day(params.get("to"), end=True)):
            qs = qs.filter(starts_at__lte=end)
        if params.get("held") in ("true", "false"):
            qs = qs.filter(held_at__isnull=params["held"] == "false")
        # vaqti qo'yilmaganlar oxirida (SQLite/PostgreSQL'da NULL tartibi har xil)
        qs = qs.order_by(F("starts_at").asc(nulls_last=True), "group__title", "lesson__module__order",
                         "lesson__order")
        return page(request, qs, lambda rows: [session_body(session) for session in rows])


class SessionInput(serializers.ModelSerializer):
    class Meta:
        model = LiveSession
        fields = ("starts_at", "join_url", "recording_url")
        extra_kwargs = {"join_url": {"allow_blank": True}, "recording_url": {"allow_blank": True}}


class SessionDetailView(StaffView):
    resource = "live"

    @extend_schema(tags=TAG, summary="Jonli dars")
    def get(self, request, pk):
        return Response(session_body(get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")))

    @extend_schema(request=SessionInput, tags=TAG, summary="Vaqt, Zoom havolasi, yozuv")
    def patch(self, request, pk):
        session = get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")
        data = SessionInput(session, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        data.save()
        audit.record(request, "live.update", f"Jonli darsni o'zgartirdi: {session.group.title} · "
                                             f"{session.lesson.title}", session, fields=sorted(data.validated_data))
        return Response(session_body(session))


class HeldView(StaffView):
    resource = "live"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=None, tags=TAG, summary="\"O'tkazildi\" — guruhda keyingi darslar ochiladi")
    def post(self, request, pk):
        session = get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")
        if service.mark_held(session, request.user):
            audit.record(request, "live.held", f"Jonli dars o'tkazildi: {session.group.title} · "
                                                f"{session.lesson.title}", session)
        return Response(session_body(session))

    @extend_schema(request=None, tags=TAG, summary="Belgini olib tashlash (xato bosilgan bo'lsa)",
                   description="Ochilib ketgan darslar qayta yopilmaydi.")
    def delete(self, request, pk):
        session = get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")
        if service.unmark_held(session):
            audit.record(request, "live.unheld", f"\"O'tkazildi\" belgisini olib tashladi: {session.group.title} · "
                                                  f"{session.lesson.title}", session)
        return Response(session_body(session))


class MarkInput(serializers.Serializer):
    candidate_id = serializers.UUIDField(help_text="O'qish id'si (`/candidates` dagi id)")
    attended = serializers.BooleanField()
    minutes = serializers.IntegerField(min_value=0, max_value=1000, required=False, allow_null=True)


def _attendance(session):
    marks = {mark.enrollment_id: mark for mark in session.attendance.all()}
    rows = Enrollment.objects.filter(group_id=session.group_id).select_related("user").order_by("user__full_name")
    items = []
    for enrollment in rows:
        mark = marks.get(enrollment.pk)
        items.append({"candidate_id": enrollment.pk, "candidate": person(enrollment.user),
                      "attended": mark.attended if mark else None,          # null — belgilanmagan
                      "minutes": mark.minutes if mark else None})
    return items


class AttendanceView(StaffView):
    resource = "live"
    actions = {"put": "update"}

    @extend_schema(tags=TAG, summary="Qatnashuv: guruh talabalari (belgilanmagan — null)")
    def get(self, request, pk):
        session = get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")
        return Response({**session_body(session), "items": _attendance(session)})

    @extend_schema(request=MarkInput(many=True), tags=TAG, summary="Qatnashuvni belgilash → dars o'tkazildi",
                   description="Faqat yuborilgan talabalar o'zgaradi. Dars hali \"O'tkazildi\" bo'lmasa — "
                               "belgilanadi (guruhda keyingi darslar ochiladi).")
    def put(self, request, pk):
        session = get_or_404(sessions_queryset(self), pk, "Jonli dars topilmadi.")
        marks = validated(MarkInput, request.data, many=True)
        ids = {mark["candidate_id"] for mark in marks}
        known = set(Enrollment.objects.filter(group_id=session.group_id, pk__in=ids).values_list("pk", flat=True))
        if ids - known:
            raise unprocessable("not_in_group", "Bu guruhda bo'lmagan talaba bor.",
                                candidate_ids=sorted(str(pk) for pk in ids - known))
        with transaction.atomic():
            for mark in marks:
                Attendance.objects.update_or_create(
                    session=session, enrollment_id=mark["candidate_id"],
                    defaults={"attended": mark["attended"], "minutes": mark.get("minutes"),
                              "marked_by": request.user})
            present = sum(1 for mark in marks if mark["attended"])
            audit.record(request, "live.attendance", f"Qatnashuvni belgiladi: {session.group.title} · "
                                                      f"{session.lesson.title} ({present}/{len(marks)})", session)
            if marks and service.mark_held(session, request.user):
                audit.record(request, "live.held", f"Jonli dars o'tkazildi: {session.group.title} · "
                                                    f"{session.lesson.title}", session)
        return Response({**session_body(session), "items": _attendance(session)})
