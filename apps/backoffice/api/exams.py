"""Modul nazorati — bo'lim testlari (`content`): sozlamalar, savollar banki (+Excel), natijalar statistikasi.

Dizayndagi "3-urinishdan keyin kursni to'xtatish" YO'Q (foydalanuvchi qarori): urinishlar tugasa talaba
bo'lim materiallarini qayta ko'radi va yana shuncha urinish oladi.
"""
from django.db.models import Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.common.exceptions import ApiError
from apps.courses.models import Difficulty, Exam, ExamQuestion, Module
from apps.courses.services import bank
from apps.learning.models import ExamAttempt
from apps.staff.services import audit

from .common import StaffView, get_or_404, page, ref, uuid_param, validated

TAG = ["admin: modul nazorati"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _exam(pk):
    return get_or_404(Exam.objects.select_related("module__course"), pk, "Test topilmadi.")


def exam_body(exam, with_stats=False, attempts=None):
    module = exam.module
    body = {
        "id": exam.pk, "title": exam.title or module.title, "course": ref(module.course),
        "module": {"id": module.pk, "title": module.title, "order": module.order},
        "question_count": exam.question_count, "time_limit_min": exam.time_limit_min, "attempts": exam.attempts,
        "pass_score": exam.pass_score, "shuffle_questions": exam.shuffle_questions,
        "shuffle_options": exam.shuffle_options, "no_return": exam.no_return,
        "bank": exam.bank.count(), "bank_active": exam.bank.filter(active=True).count(),
    }
    if with_stats:
        body["stats"] = bank.stats(exam, attempts)
    return body


def question_body(question, rates):
    pct, answers = rates.get(question.pk, (None, 0))
    options = list(question.options.all())
    correct = next((o.text for o in options if o.is_correct), None)
    return {"id": question.pk, "order": question.order, "text": question.text, "difficulty": question.difficulty,
            "active": question.active, "correct_answer": correct, "correct_pct": pct, "answers": answers,
            "options": [{"id": o.pk, "text": o.text, "is_correct": o.is_correct} for o in options]}


class ExamInput(serializers.Serializer):
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    question_count = serializers.IntegerField(min_value=1, required=False)
    time_limit_min = serializers.IntegerField(min_value=1, required=False)
    attempts = serializers.IntegerField(min_value=1, required=False)
    pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False)
    shuffle_questions = serializers.BooleanField(required=False)
    shuffle_options = serializers.BooleanField(required=False)
    no_return = serializers.BooleanField(required=False)


class ExamOptionInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    text = serializers.CharField(max_length=500)
    is_correct = serializers.BooleanField(default=False)


class ExamQuestionInput(serializers.Serializer):
    text = serializers.CharField()
    difficulty = serializers.ChoiceField(choices=Difficulty.choices, required=False)
    active = serializers.BooleanField(required=False)
    options = ExamOptionInput(many=True, required=False)


class ImportInput(serializers.Serializer):
    file = serializers.FileField()


class ExamListView(StaffView):
    resource = "content"

    @extend_schema(parameters=[OpenApiParameter("courseId"), OpenApiParameter("page", int),
                               OpenApiParameter("limit", int)],
                   tags=TAG, summary="Bo'lim testlari (kurs va bo'lim tartibida)", operation_id="admin_exams_list")
    def get(self, request):
        qs = Exam.objects.select_related("module__course").order_by("module__course__order", "module__course__title",
                                                                     "module__order")
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(module__course_id=course)
        stats = {row["exam"]: row for row in ExamAttempt.objects.filter(submitted_at__isnull=False, exam__in=qs)
                 .values("exam").annotate(candidates=Count("enrollment", distinct=True),
                                          passed=Count("enrollment", distinct=True, filter=Q(passed=True)))}

        def serialize(rows):
            items = []
            for exam in rows:
                row = stats.get(exam.pk, {"candidates": 0, "passed": 0})
                items.append({**exam_body(exam), "candidates": row["candidates"],
                              "pass_rate": round(100 * row["passed"] / row["candidates"]) if row["candidates"]
                              else None})
            return items

        return page(request, qs, serialize)


class ModuleExamView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(tags=TAG, summary="Bo'lim testi (yo'q bo'lsa `null`)")
    def get(self, request, pk):
        module = get_or_404(Module.objects.select_related("course"), pk, "Bo'lim topilmadi.")
        exam = getattr(module, "exam", None)
        if exam is None:                       # DRF `Response(None)` bo'sh tana beradi
            return HttpResponse(b"null", content_type="application/json")
        return Response(exam_body(exam))

    @extend_schema(request=ExamInput, tags=TAG, summary="Bo'lim testini yaratish yoki sozlash")
    def put(self, request, pk):
        module = get_or_404(Module.objects.select_related("course"), pk, "Bo'lim topilmadi.")
        created = getattr(module, "exam", None) is None
        exam = bank.save_exam(module, validated(ExamInput, request.data))
        audit.record(request, "exam.create" if created else "exam.update",
                     f"Bo'lim testini {'yaratdi' if created else 'sozladi'}: {module.title}", exam)
        return Response(exam_body(exam), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(tags=TAG, summary="Bo'lim testini o'chirish (urinish bo'lmasa)", responses={204: None})
    def delete(self, request, pk):
        module = get_or_404(Module.objects.select_related("course"), pk, "Bo'lim topilmadi.")
        exam = getattr(module, "exam", None)
        if exam is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        bank.delete_exam(exam)
        audit.record(request, "exam.delete", f"Bo'lim testini o'chirdi: {module.title}", module)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExamDetailView(StaffView):
    resource = "content"

    @extend_schema(parameters=[OpenApiParameter("groupId", description="statistika shu guruh bo'yicha")],
                   tags=TAG, summary="Test: sozlamalar + natijalar statistikasi (eng ko'p xato qilingan savollar)")
    def get(self, request, pk):
        exam = _exam(pk)
        attempts = ExamAttempt.objects.all()
        if (group := uuid_param(request, "groupId")):
            attempts = attempts.filter(enrollment__group_id=group)
        return Response(exam_body(exam, with_stats=True, attempts=attempts))


class QuestionListView(StaffView):
    resource = "content"

    @extend_schema(parameters=[OpenApiParameter("q"), OpenApiParameter("difficulty"),
                               OpenApiParameter("active", description="true | false"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Savollar banki (to'g'ri javob va to'g'ri javoblar foizi bilan)")
    def get(self, request, pk):
        exam = _exam(pk)
        qs = exam.bank.prefetch_related("options").order_by("order")
        params = request.query_params
        if (q := (params.get("q") or "").strip()):
            qs = qs.filter(Q(text__icontains=q) | Q(options__text__icontains=q)).distinct()
        if params.get("difficulty") in Difficulty.values:
            qs = qs.filter(difficulty=params["difficulty"])
        if params.get("active") in ("true", "false"):
            qs = qs.filter(active=params["active"] == "true")

        def serialize(rows):
            rates = bank.correct_rates(exam, [q.pk for q in rows])
            return [question_body(question, rates) for question in rows]

        return page(request, qs, serialize)

    @extend_schema(request=ExamQuestionInput, tags=TAG, summary="Savol qo'shish (2+ variant, bittasi to'g'ri)")
    def post(self, request, pk):
        exam = _exam(pk)
        question = bank.save_question(exam, None, validated(ExamQuestionInput, request.data))
        audit.record(request, "exam_question.create", f"Savol qo'shdi: {question.text[:80]}", question)
        return Response(question_body(question, {}), status=status.HTTP_201_CREATED)


class QuestionDetailView(StaffView):
    resource = "content"

    @extend_schema(request=ExamQuestionInput, tags=TAG,
                   summary="Savolni o'zgartirish (`options` — to'liq ro'yxat; `active: false` — nofaol)")
    def patch(self, request, pk):
        question = get_or_404(ExamQuestion.objects.select_related("exam"), pk, "Savol topilmadi.")
        bank.save_question(question.exam, question, validated(ExamQuestionInput, request.data, partial=True))
        audit.record(request, "exam_question.update", f"Savolni o'zgartirdi: {question.text[:80]}", question)
        return Response(question_body(question, bank.correct_rates(question.exam, [question.pk])))

    @extend_schema(tags=TAG, summary="Savolni o'chirish (javob berilmagan bo'lsa; aks holda nofaol qiling)",
                   responses={204: None})
    def delete(self, request, pk):
        question = get_or_404(ExamQuestion.objects.select_related("exam"), pk, "Savol topilmadi.")
        text = question.text[:80]
        bank.delete_question(question)
        audit.record(request, "exam_question.delete", f"Savolni o'chirdi: {text}", None, question_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class QuestionTemplateView(StaffView):
    resource = "content"

    @extend_schema(tags=TAG, summary="Excel shablon (savol, A–F variantlar, to'g'ri harf, qiyinlik)",
                   responses={(200, XLSX): bytes})
    def get(self, request, pk):
        _exam(pk)
        response = HttpResponse(bank.template(), content_type=XLSX)
        response["Content-Disposition"] = 'attachment; filename="savollar-shablon.xlsx"'
        return response


class QuestionImportView(StaffView):
    resource = "content"
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request={"multipart/form-data": ImportInput},
                   parameters=[OpenApiParameter("dryRun", description="true — faqat tekshirish, saqlamaydi")],
                   tags=TAG, summary="Excel'dan savollar (xato qator bo'lsa hech narsa saqlanmaydi)")
    def post(self, request, pk):
        exam = _exam(pk)
        upload = validated(ImportInput, request.data)["file"]
        rows, errors = bank.parse_import(upload.read())
        dry_run = request.query_params.get("dryRun") == "true"
        if errors:
            raise ApiError("validation_error", f"{len(errors)} ta qatorda xato — hech narsa saqlanmadi.",
                           status_code=status.HTTP_400_BAD_REQUEST, rows=errors, valid=len(rows))
        if dry_run:
            return Response({"created": 0, "valid": len(rows)})
        created = bank.import_questions(exam, rows)
        audit.record(request, "exam_question.import", f"Excel'dan {created} ta savol qo'shdi: {exam}", exam,
                     created=created)
        return Response({"created": created, "valid": created}, status=status.HTTP_201_CREATED)
