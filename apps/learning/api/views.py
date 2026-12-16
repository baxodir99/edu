from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..services.enrollments import enroll_open

EnrollResult = inline_serializer("EnrollResult", {
    "course_id": serializers.UUIDField(), "status": serializers.CharField(),
})


class EnrollView(APIView):
    @extend_schema(tags=["learning"], request=None, responses={200: EnrollResult, 201: EnrollResult},
                   summary="Tekin kursga yozilish")
    def post(self, request, course_id):
        enrollment, created = enroll_open(request.user, course_id)
        return Response({"course_id": enrollment.course_id, "status": enrollment.status},
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


# ---------------------------------------------------------------- 7a: o'qish zanjiri

from ..models import Enrollment  # noqa: E402
from ..services import progress as service  # noqa: E402
from . import serializers as s  # noqa: E402

ENROLLMENT_FIELDS = {
    "course_id": serializers.UUIDField(), "course": serializers.CharField(),
    "status": serializers.ChoiceField(["active", "completed", "suspended"]),
    "started": serializers.BooleanField(help_text="Guruh boshlanganmi (tekin kursda doim true)."),
    "group": serializers.DictField(allow_null=True, help_text="{id, title, startsOn, endsOn, mentors[]}"),
    "progress": serializers.IntegerField(help_text="Bajarilgan darslar, %."),
    "next_lesson_id": serializers.UUIDField(allow_null=True),
    "lessons": serializers.ListField(child=serializers.DictField()),
    "exams": serializers.ListField(child=serializers.DictField()),
}
EnrollmentBody = inline_serializer("Enrollment", ENROLLMENT_FIELDS)
EnrollmentList = inline_serializer("EnrollmentList", ENROLLMENT_FIELDS, many=True)
MaterialBody = inline_serializer("LessonMaterial", {
    "lesson_id": serializers.UUIDField(), "type": serializers.CharField(), "title": serializers.CharField(),
    "status": serializers.CharField(), "content": serializers.DictField(allow_null=True),
})


class EnrollmentsView(APIView):
    @extend_schema(tags=["learning"], responses=EnrollmentList, summary="Kurslarim")
    def get(self, request):
        latest = {}
        for enrollment in (Enrollment.objects.filter(user=request.user).select_related("course", "group")
                           .order_by("created_at")):
            latest[enrollment.course_id] = enrollment       # kursga oxirgi o'qish
        bodies = [s.enrollment_body(service.recompute(e)) for e in latest.values()]
        return Response(sorted(bodies, key=lambda body: body["course"]))


class EnrollmentView(APIView):
    @extend_schema(tags=["learning"], responses=EnrollmentBody, summary="Kursdagi o'qishim (darslar holati)")
    def get(self, request, course_id):
        enrollment = service.find_enrollment(request.user, course_id)
        return Response(s.enrollment_body(service.recompute(enrollment)))


class ProgressView(APIView):
    @extend_schema(tags=["learning"], request=s.ProgressInput, responses=EnrollmentBody,
                   summary="Progress: video (watchedSeconds), PDF (pagesViewed), slaydlar (slidesViewed)")
    def patch(self, request, course_id, lesson_id):
        data = s.ProgressInput(data=request.data)
        data.is_valid(raise_exception=True)
        enrollment = service.find_enrollment(request.user, course_id)
        values = {key: data.validated_data.get(key) for key in ("watched_seconds", "pages_viewed", "slides_viewed")}
        return Response(s.enrollment_body(service.save_progress(enrollment, lesson_id, **values)))


class CompleteView(APIView):
    @extend_schema(tags=["learning"], request=None, responses=EnrollmentBody,
                   summary="\"O'qib chiqdim\" (matn darsi)")
    def post(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        return Response(s.enrollment_body(service.complete(enrollment, lesson_id)))


class MaterialView(APIView):
    @extend_schema(tags=["learning"], responses=MaterialBody, summary="Dars materiali")
    def get(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        snap, row = service.material_row(enrollment, lesson_id)
        return Response(s.material_body(request, snap, row))


# ---------------------------------------------------------------- 7b: baholash

from django.http import HttpResponse  # noqa: E402

from ..services import assessments  # noqa: E402


def _maybe(body):
    """DRF `Response(None)` bo'sh tana qaytaradi — frontend JSON `null` kutadi."""
    return Response(body) if body is not None else HttpResponse(b"null", content_type="application/json")

Any = inline_serializer("AnyBody", {"data": serializers.DictField()})


class CheckView(APIView):
    """Kichik test (QUIZ)."""

    @extend_schema(tags=["learning"], responses=Any, summary="Kichik test savollari (javobsiz)")
    def get(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        return Response(assessments.quiz_view(enrollment, lesson_id))

    @extend_schema(tags=["learning"], request=s.AnswersInput, responses=Any,
                   summary="Kichik testni topshirish → natija + Enrollment")
    def post(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        answers = request.data.get("answers") if isinstance(request.data, dict) else None
        submission, quiz = assessments.submit_quiz(enrollment, lesson_id, answers)
        body = assessments.quiz_result(submission, quiz)
        body["enrollment"] = s.enrollment_body(service.recompute(enrollment))
        return Response(body)


class SubmissionView(APIView):
    """Topshiriq (TASK)."""

    @extend_schema(tags=["learning"], responses=Any, summary="Topshiriq javobim (yo'q bo'lsa null)")
    def get(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        task, submission = assessments.task_view(enrollment, lesson_id)
        return _maybe(assessments.submission_body(submission, task) if submission else None)

    @extend_schema(tags=["learning"], request=s.TaskInput, responses=Any,
                   summary="Topshiriqni yuborish → ekspert bahosi bilan + Enrollment")
    def post(self, request, course_id, lesson_id):
        data = s.TaskInput(data=request.data)
        data.is_valid(raise_exception=True)
        enrollment = service.find_enrollment(request.user, course_id)
        # camelCase parser qism UUID kalitlariga tegmaydi
        submission, task = assessments.submit_task(enrollment, lesson_id, request.data.get("ratings"),
                                                   request.data.get("comments"), data.validated_data.get("text", ""))
        return Response({"submission": assessments.submission_body(submission, task),
                         "enrollment": s.enrollment_body(service.recompute(enrollment))},
                        status=status.HTTP_201_CREATED)


def _exam(request, course_id, quiz_id):
    enrollment = service.find_enrollment(request.user, course_id)
    snap = service.recompute(enrollment)
    return enrollment, assessments.exam_of(snap, quiz_id)


class QuizView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Bo'lim testi (joriy urinish savollari, javobsiz)")
    def get(self, request, course_id, quiz_id):
        _, state = _exam(request, course_id, quiz_id)
        attempt = assessments.attempt_body(state.open_attempt) if state.open_attempt else None
        return Response(s.quiz_body(state, attempt))


class QuizAccessView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Testni boshlash mumkinmi")
    def get(self, request, course_id, quiz_id):
        _, state = _exam(request, course_id, quiz_id)
        return Response(assessments.access(state))


class AttemptsView(APIView):
    @extend_schema(tags=["learning"], request=None, responses=Any,
                   summary="Urinishni boshlash (ochiq urinish bo'lsa — o'sha)")
    def post(self, request, course_id, quiz_id):
        enrollment = service.find_enrollment(request.user, course_id)
        attempt = assessments.start_attempt(enrollment, quiz_id)
        return Response(assessments.attempt_body(attempt), status=status.HTTP_201_CREATED)


class CurrentAttemptView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Joriy urinish (yo'q bo'lsa null)")
    def get(self, request, course_id, quiz_id):
        _, state = _exam(request, course_id, quiz_id)
        return _maybe(assessments.attempt_body(state.open_attempt) if state.open_attempt else None)


class AnswerView(APIView):
    @extend_schema(tags=["learning"], request=s.OptionInput, responses=Any, summary="Savolga javob")
    def put(self, request, attempt_id, question_id):
        data = s.OptionInput(data=request.data)
        data.is_valid(raise_exception=True)
        attempt = assessments.answer(request.user, attempt_id, question_id, data.validated_data["option_id"])
        return Response(assessments.attempt_body(attempt, request))


class SubmitView(APIView):
    @extend_schema(tags=["learning"], request=None, responses=Any, summary="Urinishni topshirish → natija")
    def post(self, request, attempt_id):
        attempt = assessments.submit(request.user, attempt_id)
        return Response(assessments.result_body(attempt, attempt.enrollment))


class ResultView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Oxirgi natija (yo'q bo'lsa null)")
    def get(self, request, course_id, quiz_id):
        enrollment, state = _exam(request, course_id, quiz_id)
        attempt = assessments.last_attempt(enrollment, state.exam.pk)
        return _maybe(assessments.result_body(attempt, enrollment) if attempt else None)


# ---------------------------------------------------------------- 10b: yakuniy imtihon

def _final(request, course_id):
    enrollment = service.find_enrollment(request.user, course_id)
    snap = service.recompute(enrollment)
    return enrollment, snap, assessments.final_of(snap)


class FinalExamView(APIView):
    @extend_schema(tags=["learning"], responses=Any,
                   summary="Yakuniy imtihon: qismlar, qoidalar, holat, oxirgi natija (kursda bo'lmasa 404)")
    def get(self, request, course_id):
        enrollment, snap, state = _final(request, course_id)
        attempt = assessments.last_attempt(enrollment, state.exam.pk)
        result = assessments.final_result(attempt, snap) if attempt else None
        return Response(s.final_body(snap, assessments.final_access(snap), result))


class FinalAttemptsView(APIView):
    @extend_schema(tags=["learning"], request=None, responses=Any,
                   summary="Yakuniy imtihonni boshlash (ochiq urinish bo'lsa — o'sha): savollar + namunalar")
    def post(self, request, course_id):
        enrollment = service.find_enrollment(request.user, course_id)
        attempt = assessments.start_final(enrollment)
        return Response(assessments.attempt_body(attempt, request), status=status.HTTP_201_CREATED)


class FinalCurrentAttemptView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Yakuniy imtihon: joriy urinish (yo'q bo'lsa null)")
    def get(self, request, course_id):
        _, _, state = _final(request, course_id)
        return _maybe(assessments.attempt_body(state.open_attempt, request) if state.open_attempt else None)


class FinalResultView(APIView):
    @extend_schema(tags=["learning"], responses=Any, summary="Yakuniy imtihon: oxirgi natija (yo'q bo'lsa null)")
    def get(self, request, course_id):
        enrollment, snap, state = _final(request, course_id)
        attempt = assessments.last_attempt(enrollment, state.exam.pk)
        return _maybe(assessments.final_result(attempt, snap) if attempt else None)


class RatingView(APIView):
    @extend_schema(tags=["learning"], request=s.LevelInput, responses=Any,
                   summary="Yakuniy imtihon: namunaga daraja")
    def put(self, request, attempt_id, sample_id):
        data = s.LevelInput(data=request.data)
        data.is_valid(raise_exception=True)
        attempt = assessments.rate(request.user, attempt_id, sample_id, data.validated_data["level"].strip())
        return Response(assessments.attempt_body(attempt, request))


# ---------------------------------------------------------------- 10c: profil statistikasi

from ..services.stats import profile_stats  # noqa: E402

StatsBody = inline_serializer("ProfileStats", {
    "courses_completed": serializers.IntegerField(),
    "hours_learned": serializers.FloatField(help_text="Bajarilgan darslar davomiyligi, soat."),
    "streak_days": serializers.IntegerField(help_text="Ketma-ket faol kunlar."),
    "active_today": serializers.BooleanField(),
})


class StatsView(APIView):
    @extend_schema(tags=["learning"], responses=StatsBody, summary="Profil statistikasi")
    def get(self, request):
        return Response(profile_stats(request.user))
