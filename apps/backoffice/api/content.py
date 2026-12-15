"""Kontent (`content`): bo'limlar, darslar (7 tur), material, kichik test, topshiriq; fayl yuklash.

Talaba ishlatgan narsani buzadigan amal → `409 CONTENT_IN_USE` (`courses/services/editor.py`).
Admin javobida to'g'ri javoblar va ekspert bahosi BOR (talaba API'sida yo'q).
"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.common.exceptions import ApiError
from apps.courses.api.serializers import media_url
from apps.courses.models import Course, Lesson, LessonType, Module, QuizQuestionKind, VideoSource
from apps.courses.services import editor
from apps.staff.services import access, audit
from apps.uploads.models import MediaKind
from apps.uploads.services import files

from .common import IsAdminStaff, StaffView, get_or_404, validated

TAG = ["admin: kontent"]


def _course(pk):
    return get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")


def _module(pk):
    return get_or_404(Module.objects.select_related("course"), pk, "Bo'lim topilmadi.")


def _lesson(pk):
    return get_or_404(Lesson.objects.select_related("module__course"), pk, "Dars topilmadi.")


def module_body(module):
    return {"id": module.pk, "course_id": module.course_id, "order": module.order, "title": module.title,
            "duration_label": module.duration_label, "lessons": module.lessons.count()}


# ── material shakli (admin) ──

def _text(request, lesson):
    text = lesson.material
    return {"body_html": text.body_html, "read_min": text.read_min}


def _pdf(request, lesson):
    pdf = lesson.material
    return {"url": media_url(request, pdf.file), "file_name": pdf.file.name.rsplit("/", 1)[-1],
            "page_count": pdf.page_count, "downloadable": pdf.downloadable}


def _slides(request, lesson):
    return {"slides": [{"id": s.pk, "order": s.order, "image": media_url(request, s.image), "note": s.note}
                       for s in lesson.slides.all()]}


def _zoom(request, lesson):
    zoom = lesson.material
    return {"duration_min": zoom.duration_min, "agenda": zoom.agenda}


def _video(request, lesson):
    video = lesson.material
    return {"source": video.source, "url": video.url, "file": media_url(request, video.file),
            "poster": media_url(request, video.poster), "duration_sec": video.duration_sec,
            "min_watch_pct": video.min_watch_pct, "no_seek": video.no_seek}


def _quiz(request, lesson):
    quiz = lesson.material
    return {
        "instructions": quiz.instructions, "pass_score": quiz.pass_score, "show_answers": quiz.show_answers,
        "retake": quiz.retake,
        "questions": [{
            "id": q.pk, "order": q.order, "kind": q.kind, "text": q.text, "explain": q.explain,
            "answer_text": q.answer_text,
            "options": [{"id": o.pk, "text": o.text, "is_correct": o.is_correct, "match_key": o.match_key}
                        for o in q.options.all()],
        } for q in quiz.questions.prefetch_related("options")],
    }


def _assignment(request, lesson):
    task = lesson.material
    return {
        "instructions": task.instructions, "levels": task.level_list, "needs_review": task.needs_review,
        "max_file_mb": task.max_file_mb,
        "parts": [{
            "id": part.pk, "order": part.order, "title": part.title, "instruction": part.instruction,
            "expert_level": part.expert_level,
            "media": [{"id": m.pk, "kind": m.kind, "url": media_url(request, m.file),
                       "file_name": m.file.name.rsplit("/", 1)[-1]} for m in part.media.all()],
        } for part in task.parts.prefetch_related("media")],
    }


MATERIAL_BODY = {LessonType.TEXT: _text, LessonType.PDF: _pdf, LessonType.SLIDES: _slides,
                 LessonType.ZOOM: _zoom, LessonType.ZOOM_VIDEO: _video, LessonType.QUIZ: _quiz,
                 LessonType.TASK: _assignment}


def lesson_body(request, lesson, **extra):
    lesson = Lesson.objects.select_related("module__course").get(pk=lesson.pk)
    has_material = lesson.material is not None
    return {
        "id": lesson.pk, "module_id": lesson.module_id, "course_id": lesson.module.course_id,
        "order": lesson.order, "title": lesson.title, "type": lesson.type, "duration_min": lesson.duration_min,
        "has_material": has_material,
        "material": MATERIAL_BODY[lesson.type](request, lesson) if has_material else None,
        "usage": editor.lesson_usage([lesson]),          # bo'sh bo'lmasa — o'chirish/tur almashtirish yo'q
        **extra,
    }


# ── kirishlar ──

class ModuleInput(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    duration_label = serializers.CharField(max_length=50, required=False, allow_blank=True)


class OrderInput(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)


class LessonInput(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    type = serializers.ChoiceField(choices=LessonType.choices)
    duration_min = serializers.IntegerField(min_value=1, required=False)
    module_id = serializers.UUIDField(required=False)


class SlideInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    media_id = serializers.UUIDField(required=False)
    note = serializers.CharField(required=False, allow_blank=True)


class MaterialInput(serializers.Serializer):
    """Dars turiga qarab kerakli maydonlar (docs/API.md)."""
    body_html = serializers.CharField(required=False, allow_blank=True)          # text
    read_min = serializers.IntegerField(min_value=1, required=False)
    media_id = serializers.UUIDField(required=False)                               # pdf, video
    downloadable = serializers.BooleanField(required=False)
    slides = SlideInput(many=True, required=False)                                 # slides
    duration_min = serializers.IntegerField(min_value=1, required=False)          # zoom
    agenda = serializers.CharField(required=False, allow_blank=True)
    source = serializers.ChoiceField(choices=VideoSource.choices, required=False)  # video
    url = serializers.URLField(required=False, allow_blank=True)
    poster_media_id = serializers.UUIDField(required=False, allow_null=True)
    duration_sec = serializers.IntegerField(min_value=1, required=False)
    min_watch_pct = serializers.IntegerField(min_value=1, max_value=100, required=False)
    no_seek = serializers.BooleanField(required=False)


class QuizOptionInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    text = serializers.CharField(max_length=500)
    is_correct = serializers.BooleanField(required=False, default=False)
    match_key = serializers.CharField(max_length=255, required=False, allow_blank=True)


class QuizQuestionInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    kind = serializers.ChoiceField(choices=QuizQuestionKind.choices)
    text = serializers.CharField()
    explain = serializers.CharField(required=False, allow_blank=True)
    answer_text = serializers.CharField(max_length=255, required=False, allow_blank=True)
    options = QuizOptionInput(many=True, required=False)


class QuizInput(serializers.Serializer):
    instructions = serializers.CharField(max_length=500, required=False, allow_blank=True)
    pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False)
    show_answers = serializers.BooleanField(required=False)
    retake = serializers.BooleanField(required=False)
    questions = QuizQuestionInput(many=True)


class PartMediaInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    media_id = serializers.UUIDField(required=False)


class PartInput(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    title = serializers.CharField(max_length=255)
    instruction = serializers.CharField(required=False, allow_blank=True)
    expert_level = serializers.CharField(max_length=10, required=False, allow_blank=True)
    media = PartMediaInput(many=True, required=False)


class AssignmentInput(serializers.Serializer):
    instructions = serializers.CharField(required=False, allow_blank=True)
    levels = serializers.ListField(child=serializers.CharField(max_length=10), required=False)
    needs_review = serializers.BooleanField(required=False)
    max_file_mb = serializers.IntegerField(min_value=1, max_value=500, required=False)
    parts = PartInput(many=True)


# ── bo'limlar ──

class ModuleListView(StaffView):
    resource = "content"

    @extend_schema(request=ModuleInput, tags=TAG, summary="Yangi bo'lim (oxiriga)")
    def post(self, request, pk):
        course = _course(pk)
        module = editor.save_module(Module(course=course), validated(ModuleInput, request.data))
        audit.record(request, "module.create", f"Bo'lim qo'shdi: {course.title} — {module.title}", module)
        return Response(module_body(module), status=status.HTTP_201_CREATED)


class ModuleOrderView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(request=OrderInput, tags=TAG, summary="Bo'limlar tartibi (hammasi, yangi tartibda)")
    def put(self, request, pk):
        course = _course(pk)
        editor.reorder(course.modules.all(), validated(OrderInput, request.data)["ids"])
        audit.record(request, "module.reorder", f"Bo'limlar tartibini o'zgartirdi: {course.title}", course)
        return Response({"items": [module_body(m) for m in course.modules.order_by("order")]})


class ModuleDetailView(StaffView):
    resource = "content"

    @extend_schema(request=ModuleInput, tags=TAG, summary="Bo'limni o'zgartirish")
    def patch(self, request, pk):
        module = _module(pk)
        editor.save_module(module, validated(ModuleInput, request.data, partial=True))
        audit.record(request, "module.update", f"Bo'limni o'zgartirdi: {module.title}", module)
        return Response(module_body(module))

    @extend_schema(tags=TAG, summary="Bo'limni o'chirish (talaba izi bo'lmasa)", responses={204: None})
    def delete(self, request, pk):
        module = _module(pk)
        title = f"{module.course.title} — {module.title}"
        editor.delete_module(module)
        audit.record(request, "module.delete", f"Bo'limni o'chirdi: {title}", None, module_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── darslar ──

class LessonListView(StaffView):
    resource = "content"

    @extend_schema(request=LessonInput, tags=TAG, summary="Yangi dars (bo'lim oxiriga; material keyin)")
    def post(self, request, pk):
        module = _module(pk)
        data = validated(LessonInput, request.data)
        data.pop("module_id", None)
        lesson, _ = editor.save_lesson(Lesson(module=module), data)
        audit.record(request, "lesson.create", f"Dars qo'shdi: {module.title} — {lesson.title}", lesson)
        return Response(lesson_body(request, lesson), status=status.HTTP_201_CREATED)


class LessonOrderView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(request=OrderInput, tags=TAG, summary="Bo'lim ichida darslar tartibi")
    def put(self, request, pk):
        module = _module(pk)
        editor.reorder(module.lessons.all(), validated(OrderInput, request.data)["ids"])
        audit.record(request, "lesson.reorder", f"Darslar tartibini o'zgartirdi: {module.title}", module)
        return Response({"items": [{"id": lesson.pk, "order": lesson.order, "title": lesson.title,
                                    "type": lesson.type} for lesson in module.lessons.order_by("order")]})


class LessonDetailView(StaffView):
    resource = "content"

    @extend_schema(tags=TAG, summary="Dars: ma'lumot + material (to'g'ri javoblar bilan) + talaba izi")
    def get(self, request, pk):
        return Response(lesson_body(request, _lesson(pk)))

    @extend_schema(request=LessonInput, tags=TAG,
                   summary="Darsni o'zgartirish: nom, vaqt, tur (material o'chadi), boshqa bo'limga ko'chirish")
    def patch(self, request, pk):
        lesson = _lesson(pk)
        _, reset = editor.save_lesson(lesson, validated(LessonInput, request.data, partial=True))
        audit.record(request, "lesson.update", f"Darsni o'zgartirdi: {lesson.title}", lesson,
                     material_reset=reset)
        return Response(lesson_body(request, lesson, material_reset=reset))

    @extend_schema(tags=TAG, summary="Darsni o'chirish (talaba izi bo'lmasa)", responses={204: None})
    def delete(self, request, pk):
        lesson = _lesson(pk)
        title = lesson.title
        editor.delete_lesson(lesson)
        audit.record(request, "lesson.delete", f"Darsni o'chirdi: {title}", None, lesson_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class LessonMaterialView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(request=MaterialInput, tags=TAG, summary="Material: matn / PDF / slaydlar / jonli dars / video")
    def put(self, request, pk):
        lesson = _lesson(pk)
        editor.save_material(lesson, validated(MaterialInput, request.data))
        audit.record(request, "lesson.material", f"Material kiritdi: {lesson.title}", lesson)
        return Response(lesson_body(request, lesson))


class LessonQuizView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(request=QuizInput, tags=TAG, summary="Kichik test: sozlamalar va savollar (to'liq ro'yxat)")
    def put(self, request, pk):
        lesson = _lesson(pk)
        editor.save_quiz(lesson, validated(QuizInput, request.data))
        audit.record(request, "lesson.quiz", f"Kichik testni saqladi: {lesson.title}", lesson)
        return Response(lesson_body(request, lesson))


class LessonAssignmentView(StaffView):
    resource = "content"
    actions = {"put": "update"}

    @extend_schema(request=AssignmentInput, tags=TAG, summary="Topshiriq: shart, darajalar, qismlar va fayllar")
    def put(self, request, pk):
        lesson = _lesson(pk)
        editor.save_assignment(lesson, validated(AssignmentInput, request.data))
        audit.record(request, "lesson.assignment", f"Topshiriqni saqladi: {lesson.title}", lesson)
        return Response(lesson_body(request, lesson))


# ── fayl yuklash ──

class UploadInput(serializers.Serializer):
    file = serializers.FileField()
    kind = serializers.ChoiceField(choices=MediaKind.choices)


def media_body(request, media):
    return {"id": media.pk, "kind": media.kind, "file_name": media.file_name, "size": media.size,
            "url": media_url(request, media.file), "page_count": media.page_count, "width": media.width,
            "height": media.height}


class UploadView(StaffView):
    """Kontent yoki kurs (muqova) tahrirlovchilar uchun."""
    permission_classes = [IsAdminStaff]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request={"multipart/form-data": UploadInput}, tags=TAG,
                   summary="Fayl yuklash → `mediaId` (24 soat ichida materialga biriktirilmasa o'chadi)",
                   description="Turlari va chegaralari: pdf 50 MB, image 10 MB (jpg/png/webp), video 500 MB "
                               "(mp4/webm), audio 50 MB, file 100 MB (pdf/zip/docx/doc/txt).")
    def post(self, request):
        user = request.user
        if not any(access.has_perm(user, resource, action) for resource in ("content", "courses")
                   for action in ("create", "update")):
            raise ApiError("forbidden", "Fayl yuklashga ruxsat yo'q.", status_code=status.HTTP_403_FORBIDDEN)
        data = validated(UploadInput, request.data)
        media = files.store(data["file"], data["kind"], user)
        return Response(media_body(request, media), status=status.HTTP_201_CREATED)

