"""Bosh sahifa (dizayn bo'yicha) va amallar jurnali.

Har xodimga o'z ruxsati bo'yicha: ruxsati yo'q bo'lim — `null`; guruhga bog'liq ko'rsatkichlar mentorga
faqat o'z guruhlaridan (`access.scope`).
"""
from datetime import datetime, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response

from apps.admissions.models import Application, ApplicationStatus, CourseGroup
from apps.courses.models import Course, Lesson
from apps.discussions.models import Message, MessageReport, ReportStatus
from apps.discussions.services import chat as chat_service
from apps.learning.models import (
    ActivityDay, Enrollment, EnrollmentStatus, ExamAttempt, LessonProgress, LiveSession, TaskStatus, TaskSubmission,
)
from apps.payments.models import Invoice, InvoiceStatus
from apps.staff.models import AuditLog
from apps.siteconfig.services import config as siteconfig
from apps.staff.services import access

from .common import IsAdminStaff, StaffView, page, person, ref, uuid_param
from .live import session_body

TAG = ["admin: bosh sahifa"]
RECENT_EXAMS = 5


def _scope(qs, user, field, resource):
    return access.scope(qs, user, field, resource)


def weekly_activity(enrollments, today):
    """Oxirgi 7 kun: har kuni nechta talaba kurs bilan ishladi (`learning.ActivityDay`)."""
    start = today - timedelta(days=6)
    counts = dict(ActivityDay.objects.filter(enrollment__in=enrollments.values("pk"), day__gte=start)
                  .values("day").annotate(n=Count("enrollment", distinct=True)).values_list("day", "n"))
    return [{"date": day, "active": counts.get(day, 0)} for day in (start + timedelta(days=n) for n in range(7))]


def course_progress(enrollments):
    """Kurslar bo'yicha o'rtacha o'zlashtirish — saqlangan progressdan (bitta so'rov, hisoblashsiz):
    bajarilgan darslar / (talabalar × darslar). Talaba sahifasi ochilganda aniq qiymat qayta hisoblanadi."""
    rows = []
    stats = enrollments.values("course").annotate(n=Count("pk", distinct=True))
    counts = {row["course"]: row["n"] for row in stats}
    if not counts:
        return rows
    lessons = dict(Lesson.objects.filter(module__course__in=counts).values("module__course")
                   .annotate(n=Count("pk")).values_list("module__course", "n"))
    done = dict(LessonProgress.objects.filter(enrollment__in=enrollments.values("pk"), completed_at__isnull=False)
                .values("enrollment__course").annotate(n=Count("pk")).values_list("enrollment__course", "n"))
    for course in Course.objects.filter(pk__in=counts).select_related("mentor").order_by("order", "title"):
        total = counts[course.pk] * lessons.get(course.pk, 0)
        rows.append({
            "course": ref(course), "mentor": course.mentor.name if course.mentor_id else None,
            "candidates": counts[course.pk], "lessons": lessons.get(course.pk, 0),
            "modules": course.modules.count(),
            "progress": round(100 * done.get(course.pk, 0) / total) if total else 0,
        })
    return rows


def recent_exams(user):
    attempts = (_scope(ExamAttempt.objects.filter(submitted_at__isnull=False), user, "enrollment__group", "candidates")
                .select_related("enrollment__user", "enrollment__course", "exam__module").order_by("-submitted_at"))
    rows = []
    for attempt in attempts[:RECENT_EXAMS]:
        used = ExamAttempt.objects.filter(enrollment_id=attempt.enrollment_id, exam_id=attempt.exam_id,
                                          cycle=attempt.cycle, started_at__lte=attempt.started_at).count()
        rows.append({
            "id": attempt.pk, "candidate_id": attempt.enrollment_id, "candidate": person(attempt.enrollment.user),
            "course": ref(attempt.enrollment.course), "module": ref(attempt.exam.module),
            "module_order": attempt.exam.module and attempt.exam.module.order, "final": attempt.exam.is_final,
            "score": attempt.score, "sample_score": attempt.sample_score, "passed": attempt.passed,
            "attempt": used, "attempts": attempt.exam.attempts, "submitted_at": attempt.submitted_at,
        })
    return rows


class DashboardView(StaffView):
    permission_classes = [IsAdminStaff]

    @extend_schema(tags=TAG, summary="Bosh sahifa: ko'rsatkichlar, faollik, kurslar, e'tibor, so'nggi natijalar")
    def get(self, request):
        user, now, today = request.user, timezone.now(), timezone.localdate()
        month_start = timezone.make_aware(datetime(today.year, today.month, 1))
        can = lambda resource: access.has_perm(user, resource, "view")   # noqa: E731
        body = {"applications": None, "groups": None, "candidates": None, "courses": None, "activity": None,
                "exams": None, "tasks": None, "live": None, "discussions": None, "payments": None}

        if can("applications"):
            body["applications"] = {
                "pending": Application.objects.filter(status=ApplicationStatus.PENDING).count(),
                "awaiting_payment": Application.objects.filter(status=ApplicationStatus.APPROVED,
                                                               paid_at__isnull=True).count(),
            }
        if can("groups"):
            groups = _scope(CourseGroup.objects.all(), user, "pk", "groups")
            body["groups"] = {
                "running": groups.filter(starts_on__lte=today, ends_on__gte=today).count(),
                "upcoming": groups.filter(starts_on__gt=today).count(),
            }
        if can("candidates"):
            enrollments = _scope(Enrollment.objects.all(), user, "group", "candidates")
            counts = dict(enrollments.values("status").annotate(n=Count("pk")).values_list("status", "n"))
            body["candidates"] = {**{status: counts.get(status, 0) for status in EnrollmentStatus.values},
                                  "new_this_month": enrollments.filter(created_at__gte=month_start).count()}
            body["courses"] = course_progress(enrollments)
            body["activity"] = weekly_activity(enrollments, today)
            body["exams"] = recent_exams(user)
        if can("tasks"):
            tasks = _scope(TaskSubmission.objects.filter(status=TaskStatus.SUBMITTED), user, "enrollment__group",
                           "tasks")
            late = timedelta(hours=siteconfig.get().task_late_hours)    # Sozlamalar
            body["tasks"] = {"to_review": tasks.count(),
                             "late": tasks.filter(submitted_at__lt=now - late).count()}
        if can("live"):
            sessions = _scope(LiveSession.objects.select_related("group", "lesson__module", "held_by"), user, "group",
                              "live")
            week = (sessions.filter(starts_at__gte=now - timedelta(hours=3), starts_at__lte=now + timedelta(days=7),
                                    held_at__isnull=True).order_by("starts_at")[:10])
            # vaqti o'tgan, lekin "O'tkazildi" bosilmagan — zanjir to'xtab turibdi
            stale = sessions.filter(starts_at__lt=now - timedelta(hours=3), held_at__isnull=True)
            soon = Q(join_url="") & Q(starts_at__gte=now) & Q(starts_at__lte=now + timedelta(days=7))
            body["live"] = {"upcoming": [session_body(s) for s in week], "not_marked": stale.count(),
                            "without_link": [session_body(s) for s in sessions.filter(soon).order_by("starts_at")[:10]]}
        if can("discussions"):
            groups = _scope(CourseGroup.objects.all(), user, "pk", "discussions").values("pk")
            messages = Message.objects.filter(chat__group__in=groups, deleted_at__isnull=True)
            body["discussions"] = {
                "unanswered": chat_service.unanswered(messages.filter(chat__closed_at__isnull=True)).count(),
                "open_reports": MessageReport.objects.filter(message__in=messages, status=ReportStatus.OPEN).count(),
            }
        if can("payments"):
            paid = Invoice.objects.filter(status=InvoiceStatus.PAID, paid_at__gte=month_start)
            body["payments"] = {
                "month_total": paid.aggregate(total=Sum("amount"))["total"] or 0, "month_count": paid.count(),
                "pending": Invoice.objects.filter(status=InvoiceStatus.PENDING).count(),
                "needs_attention": Invoice.objects.filter(needs_attention=True).count(),
            }
        return Response(body)


class AuditListView(StaffView):
    resource = "staff"

    @extend_schema(parameters=[OpenApiParameter("actorId"), OpenApiParameter("action"),
                               OpenApiParameter("targetType"), OpenApiParameter("targetId"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Amallar jurnali")
    def get(self, request):
        qs, params = AuditLog.objects.select_related("actor"), request.query_params
        if (actor := uuid_param(request, "actorId")):
            qs = qs.filter(actor_id=actor)
        if params.get("action"):
            qs = qs.filter(action__startswith=params["action"])
        if params.get("targetType"):
            qs = qs.filter(target_type=params["targetType"])
        if params.get("targetId"):
            qs = qs.filter(target_id=params["targetId"])
        return page(request, qs.order_by("-created_at"), lambda rows: [{
            "id": row.pk, "actor": person(row.actor), "action": row.action, "summary": row.summary,
            "target_type": row.target_type or None, "target_id": row.target_id or None, "meta": row.meta,
            "ip": row.ip, "created_at": row.created_at,
        } for row in rows])
