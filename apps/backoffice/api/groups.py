"""Guruhlar: ro'yxat, yaratish, o'zgartirish, talabalar va progress matritsasi.

Ko'rinish (`access`): rolida "guruhlar" ruxsati bor xodim — hamma guruhni, mentor — o'zi biriktirilganlarini.
O'rin oshirilsa yoki qabul muddati uzaytirilsa — "joy ochildi" SMS (`applications.group_changed`),
Unfold'dagi bilan bir xil.
"""
import io

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.accounts.models import Kind, User
from apps.admissions.models import ApplicationStatus, CourseGroup
from apps.admissions.services import applications as admissions
from apps.courses.models import Course, CourseAccess, LessonType
from apps.learning.models import Attendance, Enrollment, QuizSubmission, TaskStatus, TaskSubmission
from apps.learning.services.progress import COMPLETED, CURRENT, LOCKED, course_modules
from apps.staff.services import audit

from ..progress import exam_body, snapshots, summary
from .common import StaffView, get_or_404, page, person, sort, uuid_param

TAG = ["admin: guruhlar"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _state(group, today):
    if today < group.starts_on:
        return "upcoming"
    return "finished" if today > group.ends_on else "running"


def group_body(group, today=None):
    today = today or timezone.localdate()
    return {
        "id": group.pk, "title": group.title,
        "course": {"id": group.course_id, "title": group.course.title},
        "starts_on": group.starts_on, "ends_on": group.ends_on, "state": _state(group, today),
        "capacity": group.capacity,
        "admission_opens_at": group.admission_opens_at, "admission_closes_at": group.admission_closes_at,
        "is_published": group.is_published, "admission_open": group.admission_open(),
        "mentors": [person(user) for user in group.mentors.all()],
        "counts": {"pending": group.n_pending, "approved": group.n_approved, "paid": group.n_paid,
                   "students": group.n_students},
    }


def _annotated():
    return (CourseGroup.objects.select_related("course").prefetch_related("mentors")
            .annotate(n_pending=Count("applications", filter=Q(applications__status=ApplicationStatus.PENDING),
                                      distinct=True),
                      n_approved=Count("applications", filter=Q(applications__status=ApplicationStatus.APPROVED),
                                       distinct=True),
                      n_paid=Count("applications", filter=Q(applications__paid_at__isnull=False), distinct=True),
                      n_students=Count("enrollments", distinct=True)))


def visible_group(view, pk):
    """Guruh shu view bo'limi bo'yicha ko'rinadimi (guruhlar, talabalar...) — bo'lmasa 404."""
    return get_or_404(view.scoped(_annotated(), "pk"), pk, "Guruh topilmadi.")


class GroupInput(serializers.ModelSerializer):
    course_id = serializers.PrimaryKeyRelatedField(
        source="course", queryset=Course.objects.filter(access=CourseAccess.GROUP))
    mentor_ids = serializers.PrimaryKeyRelatedField(
        source="mentors", many=True, required=False, queryset=User.objects.filter(kind=Kind.STAFF, is_active=True),
        help_text="Guruhga mentor qilib biriktirilgan xodimlar — guruh ularga ko'rinadi, baholaydi.")

    class Meta:
        model = CourseGroup
        fields = ("course_id", "title", "starts_on", "ends_on", "capacity", "admission_opens_at",
                  "admission_closes_at", "is_published", "mentor_ids")

    def validate(self, attrs):
        instance = self.instance or CourseGroup()
        for field, value in attrs.items():
            if field != "mentors":
                setattr(instance, field, value)
        try:
            instance.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from None
        return attrs

    def save(self, **kwargs):
        mentors = self.validated_data.pop("mentors", None)
        group = super().save(**kwargs)
        if mentors is not None:
            group.mentors.set(mentors)
        return group


FILTERS = [
    OpenApiParameter("courseId"), OpenApiParameter("state", description="upcoming | running | finished"),
    OpenApiParameter("q"), OpenApiParameter("sort", description="startsOn | title (oldida '-')"),
    OpenApiParameter("page", int), OpenApiParameter("limit", int),
]


class GroupListView(StaffView):
    resource = "groups"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Guruhlar (mentorga — o'zi biriktirilganlar)",
                   operation_id="admin_groups_list")
    def get(self, request):
        qs, today = self.scoped(_annotated(), "pk"), timezone.localdate()
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(course_id=course)
        state = request.query_params.get("state")
        if state == "upcoming":
            qs = qs.filter(starts_on__gt=today)
        elif state == "running":
            qs = qs.filter(starts_on__lte=today, ends_on__gte=today)
        elif state == "finished":
            qs = qs.filter(ends_on__lt=today)
        if (q := (request.query_params.get("q") or "").strip()):
            qs = qs.filter(Q(title__icontains=q) | Q(course__title__icontains=q))
        qs = sort(request, qs, {"startsOn": "starts_on", "title": "title"}, ("-starts_on",))
        return page(request, qs, lambda rows: [group_body(group, today) for group in rows])

    @extend_schema(request=GroupInput, tags=TAG, summary="Guruh ochish", responses={201: None})
    def post(self, request):
        data = GroupInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            group = data.save()
            audit.record(request, "group.create", f"Guruh ochdi: {group.title}", group)
        # yaratgan xodim o'zini mentor qilib qo'shmagan bo'lishi mumkin — javob ko'rinishdan qat'i nazar
        return Response(group_body(_annotated().get(pk=group.pk)), status=status.HTTP_201_CREATED)


class GroupDetailView(StaffView):
    resource = "groups"

    @extend_schema(tags=TAG, summary="Guruh")
    def get(self, request, pk):
        return Response(group_body(visible_group(self, pk)))

    @extend_schema(request=GroupInput, tags=TAG, summary="Guruhni o'zgartirish",
                   description="O'rin oshirilsa yoki qabul muddati uzaytirilsa — avtomatik yopilgan arizalarga "
                               "\"joy ochildi\" SMS; javobda `smsSent`.")
    def patch(self, request, pk):
        group = visible_group(self, pk)
        old_capacity, old_closes_at = group.capacity, group.admission_closes_at
        data = GroupInput(group, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            group = data.save()
            changed = sorted(request.data.keys()) if hasattr(request.data, "keys") else []
            audit.record(request, "group.update", f"Guruhni o'zgartirdi: {group.title}", group, fields=changed)
        sent = admissions.group_changed(group, old_capacity, old_closes_at)
        return Response({**group_body(_annotated().get(pk=group.pk)), "sms_sent": sent})


def _candidates(group):
    return list(Enrollment.objects.filter(group=group).select_related("user", "course", "group")
                .order_by("user__full_name"))


class GroupCandidatesView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Guruh talabalari: holat va progress")
    def get(self, request, pk):
        group = visible_group(self, pk)
        enrollments = _candidates(group)
        snaps = snapshots(enrollments)
        return Response({"items": [{
            "id": enrollment.pk, "candidate": person(enrollment.user), "status": enrollment.status,
            "enrolled_at": enrollment.created_at, "completed_at": enrollment.completed_at,
            **summary(snaps[enrollment.pk]),
        } for enrollment in enrollments]})


def _extras(group, enrollments):
    """Katakdagi qo'shimcha: kichik test eng yaxshi bali, topshiriq holati, jonli darsda qatnashuv."""
    ids = [enrollment.pk for enrollment in enrollments]
    quiz = {(row["enrollment"], row["lesson"]): row["best"] for row in
            QuizSubmission.objects.filter(enrollment__in=ids).values("enrollment", "lesson")
            .annotate(best=Max("score"))}
    task = {(enrollment, lesson): status for enrollment, lesson, status in
            TaskSubmission.objects.filter(enrollment__in=ids).values_list("enrollment", "lesson", "status")}
    attended = {(enrollment, lesson): flag for enrollment, lesson, flag in
                Attendance.objects.filter(session__group=group, enrollment__in=ids)
                .values_list("enrollment", "session__lesson", "attended")}
    return quiz, task, attended


def _cell(enrollment, row, extras):
    quiz, task, attended = extras
    key = (enrollment.pk, row.lesson.pk)
    cell = {"lesson_id": row.lesson.pk, "state": row.state}
    if row.lesson.type == LessonType.QUIZ:
        cell["score"] = quiz.get(key)
    elif row.lesson.type == LessonType.TASK:
        cell["task_status"] = task.get(key)
    elif row.lesson.type == LessonType.ZOOM:
        cell["attended"] = attended.get(key)
    return cell


def is_lagging(snap):
    """Ortda qolgan: guruh o'tkazib bo'lgan oxirgi jonli darsdan OLDINGI darslarni tugatmagan."""
    last = max((index for index, row in enumerate(snap.rows) if row.lesson.pk in snap.held), default=None)
    return last is not None and any(not row.done for row in snap.rows[:last])


def group_matrix(group, module_id=None):
    enrollments = _candidates(group)
    snaps = snapshots(enrollments)
    extras = _extras(group, enrollments)
    lessons, rows, lagging, totals = None, [], 0, []
    for enrollment in enrollments:
        snap = snaps[enrollment.pk]
        cells = [row for row in snap.rows if not module_id or str(row.module.pk) == module_id]
        if lessons is None:
            lessons = [{"id": row.lesson.pk, "title": row.lesson.title, "type": row.lesson.type,
                        "module_id": row.module.pk, "module_order": row.module.order,
                        "order": row.lesson.order} for row in cells]
        exams = [state for state in snap.exams if not module_id or str(state.module_id) == module_id]
        behind = is_lagging(snap)
        lagging += behind
        total = summary(snap)["progress"]
        totals.append(total)
        rows.append({
            "id": enrollment.pk, "candidate": person(enrollment.user), "status": enrollment.status,
            "cells": [_cell(enrollment, row, extras) for row in cells],
            "exams": [exam_body(state) for state in exams],
            "total": total, "lagging": behind,
        })
    if lessons is None:      # guruhda hali talaba yo'q — ustunlar baribir kerak
        lessons = [{"id": lesson.pk, "title": lesson.title, "type": lesson.type, "module_id": module.pk,
                    "module_order": module.order, "order": lesson.order}
                   for module in course_modules(group.course_id) if not module_id or str(module.pk) == module_id
                   for lesson in module.lessons.all()]
    tasks = TaskSubmission.objects.filter(enrollment__group=group)
    stats = {
        "candidates": len(enrollments), "capacity": group.capacity,
        "average_progress": round(sum(totals) / len(totals)) if totals else 0,
        "tasks": tasks.count(), "tasks_to_review": tasks.filter(status=TaskStatus.SUBMITTED).count(),
        "lagging": lagging,
    }
    return {"stats": stats, "lessons": lessons, "rows": rows}


MODULE_PARAM = [OpenApiParameter("moduleId", description="Faqat shu bo'lim darslari")]


class GroupProgressView(StaffView):
    resource = "candidates"

    @extend_schema(parameters=MODULE_PARAM, tags=TAG,
                   summary="Progress matritsasi: talaba × dars (+ guruh ko'rsatkichlari)")
    def get(self, request, pk):
        group = visible_group(self, pk)
        return Response(group_matrix(group, request.query_params.get("moduleId")))


STATE_TEXT = {COMPLETED: "✓", CURRENT: "…", LOCKED: ""}
TASK_TEXT = {TaskStatus.SUBMITTED: "Yuborildi", TaskStatus.ACCEPTED: "Qabul qilindi", TaskStatus.RETURNED: "Qaytarildi"}


def _cell_text(cell):
    if cell.get("score") is not None:
        return f"{cell['score']}%"
    if cell.get("task_status"):
        return TASK_TEXT.get(cell["task_status"], cell["task_status"])
    if cell.get("attended") is not None:
        return "Qatnashdi" if cell["attended"] else "Qatnashmadi"
    return STATE_TEXT.get(cell["state"], "")


class GroupProgressExportView(StaffView):
    resource = "candidates"

    @extend_schema(parameters=MODULE_PARAM, tags=TAG, summary="Progress matritsasi — Excel (.xlsx)",
                   responses={(200, XLSX): bytes})
    def get(self, request, pk):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font

        group = visible_group(self, pk)
        matrix = group_matrix(group, request.query_params.get("moduleId"))
        book = Workbook()
        sheet = book.active
        sheet.title = "Progress"
        titles = [f"{x['module_order']}.{x['order']} {x['title']}" for x in matrix["lessons"]]
        sheet.append(["Talaba", "Telefon", *titles, "Jami, %", "Ortda qolgan"])
        for cell in sheet[1]:
            cell.font, cell.alignment = Font(bold=True), Alignment(wrap_text=True, vertical="top")
        for row in matrix["rows"]:
            sheet.append([row["candidate"]["name"], row["candidate"]["phone"]]
                         + [_cell_text(cell) for cell in row["cells"]] + [row["total"], "ha" if row["lagging"] else ""])
        sheet.column_dimensions["A"].width = 32
        sheet.freeze_panes = "C2"
        buffer = io.BytesIO()
        book.save(buffer)
        audit.record(request, "group.export", f"Progress jadvalini yuklab oldi: {group.title}", group)
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response["Content-Disposition"] = f'attachment; filename="progress-{str(group.pk)[:8]}.xlsx"'
        return response
