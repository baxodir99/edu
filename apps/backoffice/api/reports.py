"""Hisobotlar (10d): kurslar va guruhlar kesimida qabul → o'qish → natija → sertifikat → tushum.

Hisob guruh KOGORTASI bo'yicha: `from`/`to` — guruh boshlangan sana oralig'i (bo'sh — hammasi); shu guruhlarning
arizalari, talabalari, imtihonlari, qatnashuvi, sertifikatlari va to'lovlari. Bitta langar — voronka sonlari
bir-biriga mos keladi (ariza → tasdiq → o'qiydi → tugatdi → sertifikat).

Ruxsat: `candidates.view` yoki `payments.view` ("Moliyachi — to'lovlar va hisobotlar"). To'lov ruxsati global —
hamma guruh; faqat mentorlik bo'lsa — o'z guruhlari. Arizalar soni `applications.view`, tushum `payments.view`
bo'lmasa — `null`. Guruhsiz (tekin) o'qishlar kirmaydi; shaxsiy ma'lumot yo'q — faqat sonlar.
"""
import io
from collections import defaultdict
from datetime import date

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.admissions.models import Application, CourseGroup
from apps.certificates.models import Certificate
from apps.common.exceptions import ApiError
from apps.learning.models import Attendance, Enrollment, EnrollmentStatus, ExamAttempt
from apps.payments.models import Invoice, InvoiceStatus
from apps.staff.services import access, audit

from .common import IsAdminStaff, StaffView, ref, uuid_param
from .payments import XLSX

TAG = ["admin: hisobotlar"]
COUNTERS = ("applications", "approved", "enrolled", "active", "completed", "failed", "certificates",
            "attendance_marks", "attended", "module_attempts", "module_passed", "final_taken", "final_passed",
            "revenue")
FILTERS = [OpenApiParameter("from", description="YYYY-MM-DD — shu kundan boshlangan guruhlar"),
           OpenApiParameter("to", description="YYYY-MM-DD — shu kungacha boshlangan guruhlar"),
           OpenApiParameter("courseId")]


def _date(request, name):
    value = request.query_params.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError("validation_error", "Sana YYYY-MM-DD ko'rinishida bo'lsin.", status_code=400,
                       fields={name: ["Noto'g'ri sana."]}) from None


def _pct(part, whole):
    return round(100 * part / whole) if whole else None


def _state(group, today):
    if group.starts_on > today:
        return "upcoming"
    return "finished" if group.ends_on < today else "running"


def _by_group(queryset, field, **annotations):
    """{guruh_id: {nom: son}} — bitta GROUP BY so'rov."""
    return {row.pop(field): row for row in queryset.values(field).annotate(**annotations)}


class CanReport(BasePermission):
    def has_permission(self, request, view):
        return any(access.has_perm(request.user, resource, "view") for resource in ("candidates", "payments"))


def visible_groups(user):
    groups = CourseGroup.objects.select_related("course")
    if access.has_perm(user, "payments", "view"):
        return groups
    return access.scope(groups, user, "pk", "candidates")


def collect(request):
    """Guruhlar (ruxsat va filtr bo'yicha) va har biri uchun xom hisoblagichlar."""
    start, end = _date(request, "from"), _date(request, "to")
    if start and end and start > end:
        raise ApiError("validation_error", "`from` `to` dan keyin bo'lmasin.", status_code=400,
                       fields={"from": ["Oraliq noto'g'ri."]})
    groups = visible_groups(request.user)
    if start:
        groups = groups.filter(starts_on__gte=start)
    if end:
        groups = groups.filter(starts_on__lte=end)
    if (course := uuid_param(request, "courseId")):
        groups = groups.filter(course_id=course)
    groups = list(groups.order_by("course__order", "course__title", "starts_on", "title"))
    ids = [group.pk for group in groups]
    counts = {pk: dict.fromkeys(COUNTERS, 0) for pk in ids}

    for row in (Enrollment.objects.filter(group__in=ids).values("group", "status").annotate(n=Count("pk"))):
        bucket = counts[row["group"]]
        bucket["enrolled"] += row["n"]
        key = {EnrollmentStatus.ACTIVE: "active", EnrollmentStatus.COMPLETED: "completed",
               EnrollmentStatus.SUSPENDED: "failed"}[row["status"]]
        bucket[key] += row["n"]
    sources = [
        _by_group(Application.objects.filter(group__in=ids), "group", applications=Count("pk"),
                  approved=Count("pk", filter=Q(approved_at__isnull=False))),
        _by_group(Certificate.objects.filter(group__in=ids, revoked_at__isnull=True), "group",
                  certificates=Count("pk")),
        _by_group(Attendance.objects.filter(enrollment__group__in=ids), "enrollment__group",
                  attendance_marks=Count("pk"), attended=Count("pk", filter=Q(attended=True))),
        _by_group(ExamAttempt.objects.filter(enrollment__group__in=ids, submitted_at__isnull=False,
                                             exam__module__isnull=False), "enrollment__group",
                  module_attempts=Count("pk"), module_passed=Count("pk", filter=Q(passed=True))),
        _by_group(ExamAttempt.objects.filter(enrollment__group__in=ids, submitted_at__isnull=False,
                                             exam__course__isnull=False), "enrollment__group",
                  final_taken=Count("enrollment", distinct=True),
                  final_passed=Count("enrollment", distinct=True, filter=Q(passed=True))),
        _by_group(Invoice.objects.filter(application__group__in=ids, status=InvoiceStatus.PAID),
                  "application__group", revenue=Sum("amount")),
    ]
    for source in sources:
        for pk, values in source.items():
            for key, value in values.items():
                counts[pk][key] += value or 0
    return groups, counts, start, end


def figures(counts, user):
    """Xom hisoblagichlardan javob: foizlar + ruxsatsiz bo'limlar `null`."""
    applications = access.has_perm(user, "applications", "view")
    payments = access.has_perm(user, "payments", "view")
    return {
        "applications": counts["applications"] if applications else None,
        "approved": counts["approved"] if applications else None,
        "enrolled": counts["enrolled"], "active": counts["active"],
        "completed": counts["completed"], "failed": counts["failed"],
        "pass_rate": _pct(counts["completed"], counts["completed"] + counts["failed"]),
        "certificates": counts["certificates"],
        "attendance_rate": _pct(counts["attended"], counts["attendance_marks"]),
        "module_exam_pass_rate": _pct(counts["module_passed"], counts["module_attempts"]),
        "final_taken": counts["final_taken"], "final_passed": counts["final_passed"],
        "revenue": counts["revenue"] if payments else None,
    }


def build(request):
    groups, counts, start, end = collect(request)
    user, today = request.user, timezone.localdate()
    courses, order = defaultdict(lambda: dict.fromkeys(COUNTERS, 0)), {}
    totals = dict.fromkeys(COUNTERS, 0)
    group_rows = []
    for group in groups:
        raw = counts[group.pk]
        order.setdefault(group.course_id, (group.course, []))[1].append(group.pk)
        for key, value in raw.items():
            courses[group.course_id][key] += value
            totals[key] += value
        group_rows.append({"group": ref(group), "course": ref(group.course), "starts_on": group.starts_on,
                           "ends_on": group.ends_on, "state": _state(group, today), **figures(raw, user)})
    course_rows = [{"course": ref(course), "groups": len(pks), **figures(courses[pk], user)}
                   for pk, (course, pks) in order.items()]
    return {"period": {"from": start, "to": end},
            "totals": {"groups": len(groups), **figures(totals, user)},
            "courses": course_rows, "groups": group_rows}


class ReportView(StaffView):
    permission_classes = [IsAdminStaff, CanReport]

    @extend_schema(parameters=FILTERS, tags=TAG,
                   summary="Hisobot: kurslar va guruhlar bo'yicha qabul, o'tish foizi, qatnashuv, sertifikat, tushum")
    def get(self, request):
        return Response(build(request))


EXCEL_COLUMNS = [("Arizalar", "applications"), ("Tasdiqlangan", "approved"), ("O'qiganlar", "enrolled"),
                 ("O'qimoqda", "active"), ("Tugatdi", "completed"), ("O'tolmadi", "failed"),
                 ("O'tish foizi", "pass_rate"), ("Sertifikat", "certificates"), ("Qatnashuv %", "attendance_rate"),
                 ("Bo'lim testi o'tish %", "module_exam_pass_rate"), ("Yakuniy topshirdi", "final_taken"),
                 ("Yakuniydan o'tdi", "final_passed"), ("Tushum (so'm)", "revenue")]
STATES = {"upcoming": "Boshlanmagan", "running": "Davom etmoqda", "finished": "Tugagan"}


class ReportExportView(StaffView):
    permission_classes = [IsAdminStaff, CanReport]

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Hisobot — Excel (Kurslar va Guruhlar varaqlari)",
                   responses={(200, XLSX): bytes})
    def get(self, request):
        from openpyxl import Workbook
        from openpyxl.styles import Font

        body = build(request)
        book = Workbook()
        courses = book.active
        courses.title = "Kurslar"
        courses.append(["Kurs", "Guruhlar", *(title for title, _ in EXCEL_COLUMNS)])
        for row in body["courses"]:
            courses.append([row["course"]["title"], row["groups"], *(row[key] for _, key in EXCEL_COLUMNS)])
        courses.append(["Jami", body["totals"]["groups"], *(body["totals"][key] for _, key in EXCEL_COLUMNS)])
        groups = book.create_sheet("Guruhlar")
        groups.append(["Kurs", "Guruh", "Boshlanadi", "Tugaydi", "Holati", *(title for title, _ in EXCEL_COLUMNS)])
        for row in body["groups"]:
            groups.append([row["course"]["title"], row["group"]["title"], row["starts_on"], row["ends_on"],
                           STATES[row["state"]], *(row[key] for _, key in EXCEL_COLUMNS)])
        for sheet in (courses, groups):
            for cell in sheet[1]:
                cell.font = Font(bold=True)
        for cell in courses[courses.max_row]:
            cell.font = Font(bold=True)
        buffer = io.BytesIO()
        book.save(buffer)
        audit.record(request, "report.export", "Hisobotni yuklab oldi")
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response["Content-Disposition"] = 'attachment; filename="hisobot.xlsx"'
        return response
