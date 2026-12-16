"""Modul nazorati — bo'lim testlari va yakuniy imtihon (`content`): sozlamalar, savollar banki (+Excel),
namunalar (yakuniy imtihon), natijalar statistikasi.

Yakuniy imtihon ham `Exam` (`final: true`) — savollar banki, Excel, statistika endpointlari bir xil
(`/exams/{id}/...`); `/exams` ro'yxatida faqat bo'lim testlari.

Dizayndagi "3-urinishdan keyin kursni to'xtatish" YO'Q (foydalanuvchi qarori): urinishlar tugasa talaba
bo'lim materiallarini qayta ko'radi va yana shuncha urinish oladi.
"""
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.common.exceptions import ApiError
from apps.courses.api.serializers import media_url
from apps.courses.models import Course, Difficulty, Exam, ExamQuestion, ExamSample, Module
from apps.courses.services import bank, final
from apps.learning.models import ExamAttempt
from apps.staff.services import audit

from .common import StaffView, get_or_404, page, ref, uuid_param, validated

TAG = ["admin: modul nazorati"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _exam(pk):
    return get_or_404(Exam.objects.select_related("module__course", "course"), pk, "Test topilmadi.")


def exam_body(exam, with_stats=False, attempts=None, request=None):
    module = exam.module
    body = {
        "id": exam.pk, "final": exam.is_final, "title": str(exam),
        "course": ref(module.course if module else exam.course),
        "module": module and {"id": module.pk, "title": module.title, "order": module.order},
        "question_count": exam.question_count, "time_limit_min": exam.time_limit_min, "attempts": exam.attempts,
        "pass_score": exam.pass_score, "shuffle_questions": exam.shuffle_questions,
        "shuffle_options": exam.shuffle_options, "no_return": exam.no_return,
        "bank": exam.bank.count(), "bank_active": exam.bank.filter(active=True).count(),
    }
    if exam.is_final:
        body.update({
            "has_test": exam.has_test, "has_samples": exam.has_samples, "sample_count": exam.sample_count,
            "sample_pass_score": exam.sample_pass_score, "near_points": float(exam.near_points),
            "levels": exam.level_list, "samples": exam.samples.count(),
            "samples_active": exam.samples.filter(active=True).count(),
        })
    if with_stats:
        body["stats"] = bank.stats(exam, attempts)
        if exam.is_final:
            body["stats"]["average_sample_score"] = _average_sample(exam, attempts)
            rates = final.sample_stats(exam, attempts)
            body["stats"]["samples"] = [sample_body(sample, rates, request)
                                        for sample in exam.samples.prefetch_related("media")]
    return body


def _average_sample(exam, attempts):
    value = attempts.filter(exam=exam, submitted_at__isnull=False).aggregate(avg=Avg("sample_score"))["avg"]
    return round(value) if value is not None else None


def sample_body(sample, rates, request):
    stats = rates.get(sample.pk, {"ratings": 0, "exact_pct": None, "near_pct": None})
    return {"id": sample.pk, "order": sample.order, "title": sample.title, "instruction": sample.instruction,
            "expert_level": sample.expert_level, "active": sample.active, **stats,
            "media": [{"id": m.pk, "kind": m.kind, "url": media_url(request, m.file),
                       "file_name": m.file.name.rsplit("/", 1)[-1]} for m in sample.media.all()]}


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
        qs = (Exam.objects.filter(module__isnull=False).select_related("module__course")
              .order_by("module__course__order", "module__course__title", "module__order"))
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
                   tags=TAG, summary="Test: sozlamalar + natijalar statistikasi (eng ko'p xato qilingan savollar; "
                                     "yakuniy imtihonda — namunalar bo'yicha ham)")
    def get(self, request, pk):
        exam = _exam(pk)
        attempts = ExamAttempt.objects.all()
        if (group := uuid_param(request, "groupId")):
            attempts = attempts.filter(enrollment__group_id=group)
        return Response(exam_body(exam, with_stats=True, attempts=attempts, request=request))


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


# ── yakuniy imtihon (10b) ──

class FinalExamInput(serializers.Serializer):
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    has_test = serializers.BooleanField(required=False, help_text="Test qismi (savollar banki).")
    has_samples = serializers.BooleanField(required=False, help_text="Namunalarni baholash qismi.")
    question_count = serializers.IntegerField(min_value=1, required=False)
    pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False, help_text="Test qismi, %.")
    sample_count = serializers.IntegerField(min_value=0, required=False, help_text="0 — hamma faol namunalar.")
    sample_pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False,
                                                 help_text="Namunalar qismi, %.")
    near_points = serializers.DecimalField(max_digits=3, decimal_places=2, min_value=0, max_value=1, required=False,
                                           help_text="Bir pog'ona farq uchun ball (aniq — 1, ko'p — 0).")
    levels = serializers.ListField(child=serializers.CharField(max_length=10), required=False,
                                   help_text="Pastdan yuqoriga, masalan [\"A2\", \"B1\", \"B2\", \"C1\"].")
    time_limit_min = serializers.IntegerField(min_value=1, required=False)
    attempts = serializers.IntegerField(min_value=1, required=False)
    shuffle_questions = serializers.BooleanField(required=False, help_text="Savollar va namunalar tartibi.")
    shuffle_options = serializers.BooleanField(required=False)
    no_return = serializers.BooleanField(required=False, help_text="Javob berilgan savol/namunaga qaytib bo'lmaydi.")


class CourseFinalExamView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(tags=TAG, summary="Kursning yakuniy imtihoni (yo'q bo'lsa `null`)")
    def get(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        exam = final.final_of(course)
        if exam is None:
            return HttpResponse(b"null", content_type="application/json")
        return Response(exam_body(exam))

    @extend_schema(request=FinalExamInput, tags=TAG,
                   summary="Yakuniy imtihonni yaratish yoki sozlash (test va/yoki namunalar)")
    def put(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        created = final.final_of(course) is None
        exam = final.save_final(course, validated(FinalExamInput, request.data))
        audit.record(request, "final_exam.create" if created else "final_exam.update",
                     f"Yakuniy imtihonni {'yaratdi' if created else 'sozladi'}: {course.title}", exam)
        return Response(exam_body(exam), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(tags=TAG, summary="Yakuniy imtihonni o'chirish (urinish bo'lmasa)", responses={204: None})
    def delete(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        exam = final.final_of(course)
        if exam is not None:
            final.delete_final(exam)
            audit.record(request, "final_exam.delete", f"Yakuniy imtihonni o'chirdi: {course.title}", course)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SampleMediaInput(serializers.Serializer):
    id = serializers.UUIDField(required=False, help_text="Mavjud fayl (qoldirish uchun).")
    media_id = serializers.UUIDField(required=False, help_text="`POST /uploads` natijasi (audio/video/rasm/fayl).")


class SampleInput(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    instruction = serializers.CharField(required=False, allow_blank=True)
    expert_level = serializers.CharField(max_length=10, help_text="Rasmiy baho — darajalardan biri.")
    active = serializers.BooleanField(required=False)
    media = SampleMediaInput(many=True, required=False, help_text="To'liq ro'yxat (tartib bilan).")


def _final_exam(pk):
    exam = _exam(pk)
    if not exam.is_final:
        raise ApiError("not_found", "Namunalar faqat yakuniy imtihonda.", status_code=status.HTTP_404_NOT_FOUND)
    return exam


class SampleListView(StaffView):
    resource = "content"

    @extend_schema(tags=TAG, summary="Yakuniy imtihon namunalari (rasmiy baho va statistika bilan)")
    def get(self, request, pk):
        exam = _final_exam(pk)
        rates = final.sample_stats(exam)
        return Response({"items": [sample_body(sample, rates, request)
                                   for sample in exam.samples.prefetch_related("media")]})

    @extend_schema(request=SampleInput, tags=TAG, summary="Namuna qo'shish (kamida bitta fayl)")
    def post(self, request, pk):
        exam = _final_exam(pk)
        sample = final.save_sample(exam, None, validated(SampleInput, request.data))
        audit.record(request, "exam_sample.create", f"Namuna qo'shdi: {sample.title}", sample)
        return Response(sample_body(sample, {}, request), status=status.HTTP_201_CREATED)


class SampleDetailView(StaffView):
    resource = "content"

    def _sample(self, pk):
        return get_or_404(ExamSample.objects.select_related("exam"), pk, "Namuna topilmadi.")

    @extend_schema(request=SampleInput, tags=TAG,
                   summary="Namunani o'zgartirish (`media` — to'liq ro'yxat; `active: false` — nofaol)")
    def patch(self, request, pk):
        sample = self._sample(pk)
        final.save_sample(sample.exam, sample, validated(SampleInput, request.data, partial=True))
        audit.record(request, "exam_sample.update", f"Namunani o'zgartirdi: {sample.title}", sample)
        return Response(sample_body(sample, final.sample_stats(sample.exam), request))

    @extend_schema(tags=TAG, summary="Namunani o'chirish (baholanmagan bo'lsa; aks holda nofaol qiling)",
                   responses={204: None})
    def delete(self, request, pk):
        sample = self._sample(pk)
        title = sample.title
        final.delete_sample(sample)
        audit.record(request, "exam_sample.delete", f"Namunani o'chirdi: {title}", None, sample_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)
