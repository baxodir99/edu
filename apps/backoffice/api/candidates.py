"""Talabalar (o'qishlar): ro'yxat, yo'l xaritasi, topshiriqlar, testlar, kichik testlar, qatnashuv;
amallar — SMS, guruhni almashtirish, qo'shimcha urinish (dizayn: talaba profili).

Admin API'da "candidate" (talaba) = bitta o'qish (`learning.Enrollment`): talaba + kurs + guruh.
`id` — o'qish id'si. Ko'rinish: rolida "talabalar" ruxsati bor — hammasi; mentor — o'z guruhlaridagilar
(tekin kurs o'qishlari guruhsiz — mentorga ko'rinmaydi).
"""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.admissions.models import Application, CourseGroup
from apps.integrations import sms
from apps.integrations.base import IntegrationError
from apps.learning.models import Attendance, Enrollment, ExamAttempt, ExamGrant, QuizSubmission, TaskSubmission
from apps.learning.services import progress as learning
from apps.staff.services import audit

from ..progress import exam_body, roadmap, snapshots, summary
from .common import StaffView, get_or_404, page, person, ref, sort, unprocessable, uuid_param, validated
from .tasks import submission_row

TAG = ["admin: talabalar"]
FILTERS = [
    OpenApiParameter("groupId"), OpenApiParameter("courseId"),
    OpenApiParameter("status", description="active | completed | suspended"),
    OpenApiParameter("q", description="F.I.Sh., telefon yoki JShShIR"),
    OpenApiParameter("sort", description="name | enrolledAt (oldida '-')"),
    OpenApiParameter("page", int), OpenApiParameter("limit", int),
]


def candidates_queryset(view):
    return view.scoped(Enrollment.objects.select_related("user", "course", "group"), "group")


def visible_candidate(view, pk):
    return get_or_404(candidates_queryset(view), pk, "Talaba topilmadi.")


def candidate_body(enrollment, snap):
    return {
        "id": enrollment.pk, "candidate": {**person(enrollment.user), "email": enrollment.user.email},
        "course": ref(enrollment.course), "group": ref(enrollment.group), "status": enrollment.status,
        "enrolled_at": enrollment.created_at, "completed_at": enrollment.completed_at,
        **summary(snap),
    }


class CandidateListView(StaffView):
    resource = "candidates"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Talabalar (o'qishlar)", operation_id="admin_candidates_list")
    def get(self, request):
        qs, params = candidates_queryset(self), request.query_params
        if (group := uuid_param(request, "groupId")):
            qs = qs.filter(group_id=group)
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(course_id=course)
        if (q := (params.get("q") or "").strip()):
            qs = qs.filter(Q(user__full_name__icontains=q) | Q(user__phone__contains=q) | Q(user__citizen__pinfl=q))
        # holat tablari ustidagi sonlar — holat filtridan oldin
        counts = dict(qs.order_by().values("status").annotate(n=Count("pk")).values_list("status", "n"))
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        qs = sort(request, qs, {"name": "user__full_name", "enrolledAt": "created_at",
                                "lastActivityAt": "last_activity_at"}, ("-created_at",))

        def serialize(rows):
            snaps = snapshots(rows)
            return [candidate_body(enrollment, snaps[enrollment.pk]) for enrollment in rows]

        response = page(request, qs, serialize)
        response.data["counts"] = {status: counts.get(status, 0) for status in ("active", "completed", "suspended")}
        return response


class CandidateDetailView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Talaba: holat, yo'l xaritasi (bo'lim → darslar → test)")
    def get(self, request, pk):
        enrollment = visible_candidate(self, pk)
        snap = snapshots([enrollment])[enrollment.pk]
        return Response({**candidate_body(enrollment, snap), "modules": roadmap(snap),
                         "next_lesson_id": snap.next_lesson_id})


class CandidateTasksView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Talabaning topshiriq javoblari")
    def get(self, request, pk):
        enrollment = visible_candidate(self, pk)
        rows = (TaskSubmission.objects.filter(enrollment=enrollment)
                .select_related("lesson__module", "reviewed_by", "enrollment__user").order_by("submitted_at"))
        return Response({"items": [submission_row(row) for row in rows]})


class CandidateExamsView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Talabaning bo'lim testi va yakuniy imtihon urinishlari (`final: true`)")
    def get(self, request, pk):
        enrollment = visible_candidate(self, pk)
        rows = ExamAttempt.objects.filter(enrollment=enrollment).select_related("exam__module").order_by("started_at")
        return Response({"items": [{
            "id": attempt.pk, "exam_id": attempt.exam_id, "module": ref(attempt.exam.module),
            "final": attempt.exam.is_final, "sample_score": attempt.sample_score,
            "cycle": attempt.cycle, "started_at": attempt.started_at, "deadline": attempt.deadline,
            "submitted_at": attempt.submitted_at, "auto_submitted": attempt.auto_submitted,
            "correct": attempt.correct, "total": attempt.total, "score": attempt.score, "passed": attempt.passed,
        } for attempt in rows]})


class CandidateQuizzesView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Talabaning kichik test javoblari (har topshirish)")
    def get(self, request, pk):
        enrollment = visible_candidate(self, pk)
        rows = QuizSubmission.objects.filter(enrollment=enrollment).select_related("lesson").order_by("created_at")
        return Response({"items": [{
            "id": row.pk, "lesson": ref(row.lesson), "submitted_at": row.created_at, "correct": row.correct,
            "total": row.total, "score": row.score, "passed": row.passed,
            "wrong_question_ids": row.wrong_question_ids,
        } for row in rows]})


class CandidateAttendanceView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Talabaning jonli darslarda qatnashuvi")
    def get(self, request, pk):
        enrollment = visible_candidate(self, pk)
        marks = {mark.session_id: mark for mark in Attendance.objects.filter(enrollment=enrollment)}
        sessions = (enrollment.group.live_sessions.select_related("lesson__module")
                    if enrollment.group_id else [])
        items = []
        for session in sessions:
            mark = marks.get(session.pk)
            items.append({"session_id": session.pk, "lesson": ref(session.lesson), "starts_at": session.starts_at,
                          "held_at": session.held_at, "attended": mark.attended if mark else None,
                          "minutes": mark.minutes if mark else None})
        return Response({"items": items})


# --- amallar (rolida "talabalar: o'zgartirish" bo'lgan xodim; mentorga ochilmaydi) ---

SMS_MAX = 100


class SmsInput(serializers.Serializer):
    candidate_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=SMS_MAX,
                                          help_text="O'qish id'lari (`/candidates` dagi id).")
    text = serializers.CharField(max_length=300)


class SmsView(StaffView):
    resource = "candidates"
    actions = {"post": "update"}

    @extend_schema(request=SmsInput, tags=TAG, summary=f"SMS yuborish (bir yoki bir nechta talabaga, ≤{SMS_MAX})",
                   description="Javob: `sent` — ketganlar soni, `failed` — ketmagan talabalar id'lari. "
                               "Bir telefonga bitta SMS (bir talaba ikki kursda bo'lsa ham).")
    def post(self, request):
        data = validated(SmsInput, request.data)
        rows = list(candidates_queryset(self).filter(pk__in=data["candidate_ids"]))
        if len(rows) != len(set(data["candidate_ids"])):
            raise unprocessable("not_found", "Ba'zi talabalar topilmadi.")
        sent, failed, phones = 0, [], set()
        for enrollment in rows:
            phone = enrollment.user.phone
            if phone in phones:
                continue
            phones.add(phone)
            try:
                sms.send(phone, data["text"])
                sent += 1
            except IntegrationError:
                failed.append(str(enrollment.pk))
        audit.record(request, "candidate.sms", f"SMS yubordi: {sent} ta talabaga", None,
                     text=data["text"], failed=len(failed))
        return Response({"sent": sent, "failed": failed})


class MoveInput(serializers.Serializer):
    group_id = serializers.UUIDField(help_text="Shu kursning tugamagan boshqa guruhi.")


class MoveView(StaffView):
    resource = "candidates"
    actions = {"post": "update"}

    @extend_schema(request=MoveInput, tags=TAG, summary="Guruhni almashtirish (shu kurs ichida)",
                   description="Ariza ham yangi guruhga o'tadi. Eski guruhdagi qatnashuv tarixi saqlanadi; "
                               "jonli darslar holati yangi guruhniki bo'yicha hisoblanadi.")
    def post(self, request, pk):
        enrollment = visible_candidate(self, pk)
        target_id = validated(MoveInput, request.data)["group_id"]
        with transaction.atomic():
            target = CourseGroup.objects.select_for_update().filter(pk=target_id).first()
            if target is None or target.course_id != enrollment.course_id:
                raise unprocessable("group_not_allowed", "Guruh shu kursniki emas.")
            if target.pk == enrollment.group_id:
                raise unprocessable("group_not_allowed", "Talaba allaqachon shu guruhda.")
            if target.ends_on < timezone.localdate():
                raise unprocessable("group_not_allowed", "Bu guruh tugagan.")
            if target.enrollments.count() >= target.capacity:
                raise unprocessable("group_full", "Guruhda bo'sh o'rin yo'q.")
            old = enrollment.group
            Application.objects.filter(candidate=enrollment.user, group=old).update(group=target)
            enrollment.group = target
            enrollment.save(update_fields=["group", "updated_at"])
            audit.record(request, "candidate.move", f"Guruhini almashtirdi: {enrollment.user.full_name} — "
                                                    f"{old.title if old else '—'} → {target.title}", enrollment,
                         old_group=str(old.pk) if old else None, new_group=str(target.pk))
        snap = snapshots([enrollment])[enrollment.pk]
        return Response(candidate_body(enrollment, snap))


class ExtraAttemptInput(serializers.Serializer):
    exam_id = serializers.UUIDField(help_text="Bo'lim testi (`modules[].exam.examId`) yoki yakuniy imtihon "
                                              "(`finalExam.examId`) id'si.")
    extra = serializers.IntegerField(min_value=1, max_value=5, default=1)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class ExtraAttemptView(StaffView):
    resource = "candidates"
    actions = {"post": "update"}

    @extend_schema(request=ExtraAttemptInput, tags=TAG, summary="Qo'shimcha urinish berish",
                   description="Joriy siklga urinish qo'shadi. Test ochiq (urinish qolgan) yoki guruh tugab "
                               "\"o'tolmadi\" bo'lganda beriladi. Urinishlar tugab bo'lim materiallari "
                               "nollangan bo'lsa (`review`) — kerak emas: qayta ko'rgach yangi sikl ochiladi.")
    def post(self, request, pk):
        enrollment = visible_candidate(self, pk)
        data = validated(ExtraAttemptInput, request.data)
        snap = learning.recompute(enrollment)
        state = _exam_or_final(snap, data["exam_id"])
        if state is None:
            raise unprocessable("not_found", "Bu kursda bunday bo'lim testi yo'q.")
        if state.status not in (learning.AVAILABLE, learning.FAILED):
            message = {learning.PASSED: "Talaba bu testdan o'tgan.",
                       learning.REVIEW: "Urinishlar tugagan: talaba bo'lim materiallarini qayta ko'rgach yangi "
                                        "urinishlar o'zi ochiladi.",
                       learning.LOCKED: "Test hali ochilmagan: talaba bo'lim darslarini tugatmagan."
                       if state.module_id else "Yakuniy imtihon hali ochilmagan: talaba darslar va bo'lim "
                                               "testlarini tugatmagan."}[state.status]
            raise unprocessable("attempt_not_allowed", message, status=state.status)
        ExamGrant.objects.create(enrollment=enrollment, exam=state.exam, cycle=state.cycle, extra=data["extra"],
                                 reason=data.get("reason", ""), granted_by=request.user)
        audit.record(request, "candidate.extra_attempt",
                     f"Qo'shimcha urinish berdi (+{data['extra']}): {enrollment.user.full_name} — "
                     f"{state.exam}", enrollment, exam=str(state.exam.pk))
        state = _exam_or_final(learning.recompute(enrollment), data["exam_id"])
        return Response(exam_body(state))


def _exam_or_final(snap, exam_id):
    if snap.final is not None and str(snap.final.exam.pk) == str(exam_id):
        return snap.final
    return snap.exam(exam_id)
