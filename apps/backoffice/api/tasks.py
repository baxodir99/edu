"""Topshiriq (TASK) javoblarini tekshirish: navbat, ko'rish, qabul qilish / qaytarish.

Zanjir mentorni kutmaydi (7-bosqich qarori) — bu tekshiruv talabaga izoh va hisobot uchun.
Qaytarilgan javobni talaba qayta yuboradi (`POST .../submission`).
"""
from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.courses.api.serializers import media_url
from apps.learning.models import TaskSubmission
from apps.learning.services import assessments
from apps.learning.services.progress import _material
from apps.staff.services import audit

from .common import CommentInput, StaffView, get_or_404, page, person, ref, sort, unprocessable, uuid_param, validated

TAG = ["admin: topshiriqlar"]
FILTERS = [
    OpenApiParameter("status", description="submitted (tekshirilmagan) | accepted | returned"),
    OpenApiParameter("groupId"), OpenApiParameter("courseId"), OpenApiParameter("q"),
    OpenApiParameter("sort", description="submittedAt (oldida '-')"),
    OpenApiParameter("page", int), OpenApiParameter("limit", int),
]


def tasks_queryset(view):
    qs = TaskSubmission.objects.select_related(
        "enrollment__user", "enrollment__group", "enrollment__course", "lesson__module", "reviewed_by")
    return view.scoped(qs, "enrollment__group")


def submission_row(row):
    enrollment = row.enrollment
    return {
        "id": row.pk, "status": row.status, "candidate_id": enrollment.pk, "candidate": person(enrollment.user),
        "group": ref(enrollment.group), "course": ref(enrollment.course),
        "lesson": {"id": row.lesson_id, "title": row.lesson.title, "module_order": row.lesson.module.order},
        "submitted_at": row.submitted_at, "reviewed_at": row.reviewed_at, "reviewed_by": person(row.reviewed_by),
        "mentor_comment": row.mentor_comment,
    }


def submission_detail(request, row):
    task = _material(row.lesson, "assignment")
    levels = task.level_list if task else []
    answers = {answer.part_id: answer for answer in row.answers.select_related("part")}
    parts = []
    for part in (task.parts.prefetch_related("media") if task else []):
        answer = answers.get(part.pk)
        level = answer.level if answer else None
        difference = (levels.index(level) - levels.index(part.expert_level)
                      if level in levels and part.expert_level in levels else None)
        parts.append({
            "id": part.pk, "title": part.title, "instruction": part.instruction,
            "media": [{"kind": m.kind, "url": media_url(request, m.file)} for m in part.media.all()],
            "expert_level": part.expert_level, "level": level, "comment": answer.comment if answer else "",
            "difference": difference,                # 0 — mos keldi, ±N — N daraja farq
        })
    return {**submission_row(row), "text": row.text, "levels": levels,
            "instructions": task.instructions if task else "", "parts": parts}


class TaskListView(StaffView):
    resource = "tasks"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Topshiriq javoblari (tekshirish navbati)",
                   operation_id="admin_tasks_list")
    def get(self, request):
        qs, params = tasks_queryset(self), request.query_params
        if (group := uuid_param(request, "groupId")):
            qs = qs.filter(enrollment__group_id=group)
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(enrollment__course_id=course)
        if (q := (params.get("q") or "").strip()):
            qs = qs.filter(Q(enrollment__user__full_name__icontains=q) | Q(enrollment__user__phone__contains=q))
        counts = dict(qs.order_by().values("status").annotate(n=Count("pk")).values_list("status", "n"))
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        # tekshirish navbati: eng eskisi birinchi
        qs = sort(request, qs, {"submittedAt": "submitted_at"}, ("submitted_at",))
        response = page(request, qs, lambda rows: [submission_row(row) for row in rows])
        response.data["counts"] = {status: counts.get(status, 0) for status in ("submitted", "accepted", "returned")}
        return response


class TaskDetailView(StaffView):
    resource = "tasks"

    @extend_schema(tags=TAG, summary="Javob: qismlar, talaba va ekspert darajasi, farq")
    def get(self, request, pk):
        return Response(submission_detail(request, get_or_404(tasks_queryset(self), pk, "Javob topilmadi.")))


class ReturnInput(serializers.Serializer):
    comment = serializers.CharField(max_length=2000, help_text="Talaba nimani tuzatishi kerak.")


def _review(view, request, pk, accept, comment):
    row = get_or_404(tasks_queryset(view), pk, "Javob topilmadi.")
    try:
        assessments.review_task(row, request.user, accept, comment)
    except ValueError as exc:
        raise unprocessable("comment_required", str(exc)) from None
    verb = "qabul qildi" if accept else "qaytardi"
    audit.record(request, "task.accept" if accept else "task.return",
                 f"Topshiriqni {verb}: {row.enrollment.user.full_name} — {row.lesson.title}", row)
    return Response(submission_detail(request, row))


class TaskAcceptView(StaffView):
    resource = "tasks"
    actions = {"post": "update"}

    @extend_schema(request=CommentInput, tags=TAG, summary="Qabul qilish (izoh ixtiyoriy)")
    def post(self, request, pk):
        return _review(self, request, pk, True, validated(CommentInput, request.data).get("comment", ""))


class TaskReturnView(StaffView):
    resource = "tasks"
    actions = {"post": "update"}

    @extend_schema(request=ReturnInput, tags=TAG, summary="Qaytarish (izoh shart) — talaba qayta yuboradi")
    def post(self, request, pk):
        return _review(self, request, pk, False, validated(ReturnInput, request.data)["comment"])
