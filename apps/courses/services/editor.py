"""Kontentni tahrirlash (admin panel API, 9c): kurs → bo'limlar → darslar → material.

Versiyalash yo'q (foydalanuvchi qarori) — tahrir darhol hamma guruhga tushadi. Shuning uchun talaba
ishlatgan narsani buzadigan amallar taqiqlanadi (`409 CONTENT_IN_USE`, `details.usage`):
- dars/bo'limni o'chirish va dars turini o'zgartirish — darsda talaba izi bo'lsa;
- topshiriq qismini o'chirish — qismga javob bo'lsa.
O'quv jadvallari kontentga CASCADE bilan bog'langan: tekshiruvsiz o'chirish talaba natijalarini ham o'chirardi.

Ruxsat etilgan: matn/sozlama tahriri, yangi dars/savol/qism qo'shish, tartib, material almashtirish.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.siteconfig.services import config as siteconfig
from apps.uploads.models import MediaKind
from apps.uploads.services import files

from ..models import (
    MATERIAL_RELATION, AssignmentPart, Lesson, LessonAssignment, LessonPdf, LessonQuiz, LessonText, LessonType,
    LessonVideo, LessonZoom, MediaKind as PartMediaKind, Mentor, Module, PartMedia, QuizOption, QuizQuestion,
    QuizQuestionKind, Requirement, Slide, VideoSource, level_list,
)


# ── xatolar ──

def invalid(message, field=None, **fields):
    errors = dict(fields)
    if field:
        errors[field] = [message]
    return ApiError("validation_error", message, status_code=status.HTTP_400_BAD_REQUEST, fields=errors or None)


def in_use(message, usage):
    return ApiError("content_in_use", message, status_code=status.HTTP_409_CONFLICT, usage=usage)


def _full_clean(obj, exclude=None):
    try:
        obj.full_clean(exclude=exclude, validate_unique=False, validate_constraints=False)
    except ValidationError as error:
        fields = {name: list(messages) for name, messages in error.message_dict.items()}
        first = next(iter(fields.values()))[0]
        raise ApiError("validation_error", first, status_code=status.HTTP_400_BAD_REQUEST, fields=fields) from None


# ── talaba izi ──

def lesson_usage(lessons):
    """Darslar bo'yicha talaba izi soni. 0 bo'lmasa — o'chirish/tur almashtirish taqiqlanadi."""
    from apps.learning.models import Attendance, LessonProgress, LiveSession, QuizSubmission, TaskSubmission

    ids = [lesson.pk for lesson in lessons]
    usage = {
        "progress": LessonProgress.objects.filter(lesson__in=ids).count(),
        "quiz_submissions": QuizSubmission.objects.filter(lesson__in=ids).count(),
        "task_submissions": TaskSubmission.objects.filter(lesson__in=ids).count(),
        "live_held": LiveSession.objects.filter(lesson__in=ids, held_at__isnull=False).count()
        + Attendance.objects.filter(session__lesson__in=ids).count(),
    }
    return {key: value for key, value in usage.items() if value}


def module_usage(module):
    from apps.learning.models import ExamAttempt

    usage = lesson_usage(list(module.lessons.all()))
    attempts = ExamAttempt.objects.filter(exam__module=module).count()
    if attempts:
        usage["exam_attempts"] = attempts
    return usage


# ── tartib ──

def next_order(queryset):
    return (queryset.aggregate(top=Max("order"))["top"] or 0) + 1


def reorder(queryset, ids, field="ids"):
    """`ids` — shu ro'yxatdagi HAMMA elementlar yangi tartibda (1, 2, 3...)."""
    current = {str(pk): pk for pk in queryset.values_list("pk", flat=True)}
    wanted = [str(pk) for pk in ids]
    if sorted(wanted) != sorted(current) or len(set(wanted)) != len(wanted):
        raise invalid("Ro'yxatdagi hamma elementlar bir martadan berilishi kerak.", field)
    with transaction.atomic():
        for order, pk in enumerate(wanted, start=1):
            queryset.filter(pk=current[pk]).update(order=order)


# ── kurs ──

COURSE_FIELDS = ("title", "category", "access", "level", "hours", "price", "summary", "description",
                 "intro_video_url", "order")


def save_course(course, data, user):
    """Yaratish yoki qisman yangilash. Ro'yxatlar (outcomes, topics, requirements)
    berilsa — to'liq almashtiriladi."""
    for name in COURSE_FIELDS:
        if name in data:
            setattr(course, name, data[name])
    if "mentor_id" in data:
        mentor = Mentor.objects.filter(pk=data["mentor_id"]).first()
        if mentor is None:
            raise invalid("Mentor topilmadi.", "mentorId")
        course.mentor = mentor
    for name in ("outcomes", "topics"):
        if name in data:
            setattr(course, name, "\n".join(item.strip() for item in data[name] if item.strip()))
    if data.get("cover_media_id"):
        files.attach(files.resolve(data["cover_media_id"], [MediaKind.IMAGE], "coverMediaId"), course, "cover")
    elif data.get("cover_media_id") is None and "cover_media_id" in data:
        course.cover = ""
    if data.get("intro_video_media_id"):
        files.attach(files.resolve(data["intro_video_media_id"], [MediaKind.VIDEO], "introVideoMediaId"),
                     course, "intro_video")
    elif data.get("intro_video_media_id") is None and "intro_video_media_id" in data:
        course.intro_video = ""
    if not course.mentor_id:
        raise invalid("Mentorni tanlang.", "mentorId")
    _full_clean(course)
    with transaction.atomic():
        course.save()
        if "requirements" in data:
            course.requirements.all().delete()
            Requirement.objects.bulk_create([
                Requirement(course=course, order=n, text=item["text"], kind=item.get("kind") or "knowledge")
                for n, item in enumerate(data["requirements"], start=1)
            ])
    return course


def issues(course):
    """Nashrdan oldin tekshiruv ("Ko'rib chiqish"): `error` — nashr qilinmaydi, `warning` — e'tibor."""
    found = []

    def add(level, code, message, **ref):
        found.append({"level": level, "code": code, "message": message, **ref})

    modules = list(course.modules.prefetch_related("lessons").select_related("exam"))
    if not modules or not any(m.lessons.all() for m in modules):
        add("error", "no_lessons", "Kursda dars yo'q.")
    if not course.summary:
        add("error", "no_summary", "Qisqa tavsif yozilmagan.")
    if not course.cover:
        add("warning", "no_cover", "Muqova rasmi yuklanmagan.")
    for module in modules:
        lessons = list(module.lessons.all())
        if not lessons:
            add("warning", "empty_module", f"\"{module.title}\" bo'limida dars yo'q.", module_id=module.pk)
        for lesson in lessons:
            if lesson.material is None:
                add("warning", "no_material", f"\"{lesson.title}\" darsiga material kiritilmagan.",
                    lesson_id=lesson.pk)
        exam = getattr(module, "exam", None)
        if exam is not None:
            active = exam.bank.filter(active=True).count()
            if active < exam.question_count:
                add("warning", "small_bank", f"\"{module.title}\" testida faol savollar {active} ta, urinishga "
                    f"{exam.question_count} ta kerak.", module_id=module.pk, exam_id=exam.pk)
    from .final import issues as final_issues

    found.extend(final_issues(course))
    return found


def set_published(course, published):
    if published:
        errors = [item for item in issues(course) if item["level"] == "error"]
        if errors:
            raise ApiError("not_ready", errors[0]["message"], status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                           issues=errors)
    if course.is_published == published:
        return False
    course.is_published = published
    course.save(update_fields=["is_published", "updated_at"])
    return True


def delete_course(course):
    if course.groups.exists() or course.enrollments.exists():
        raise in_use("Kursda guruh yoki talaba bor — o'chirib bo'lmaydi (nashrdan oling).",
                     {"groups": course.groups.count(), "enrollments": course.enrollments.count()})
    course.delete()


# ── bo'lim ──

def save_module(module, data):
    for name in ("title", "duration_label"):
        if name in data:
            setattr(module, name, data[name])
    if module._state.adding:
        module.order = next_order(module.course.modules.all())
    _full_clean(module, exclude=["course"])
    module.save()
    return module


def delete_module(module):
    usage = module_usage(module)
    if usage:
        raise in_use("Bo'limda talabalar o'qigan — o'chirib bo'lmaydi.", usage)
    module.delete()


# ── dars ──

def _drop_material(lesson):
    name = MATERIAL_RELATION.get(lesson.type)
    if name == "slides":
        lesson.slides.all().delete()
    elif name:
        model = Lesson._meta.get_field(name).related_model
        model.objects.filter(lesson=lesson).delete()


def save_lesson(lesson, data):
    """Yaratish yoki yangilash. Tur o'zgarsa eski material o'chadi (`material_reset`), faqat talaba izi
    bo'lmasa. `module_id` — shu kurs ichida boshqa bo'limga ko'chirish (oxiriga)."""
    reset = False
    if "module_id" in data and not lesson._state.adding and str(data["module_id"]) != str(lesson.module_id):
        target = Module.objects.filter(pk=data["module_id"], course_id=lesson.module.course_id).first()
        if target is None:
            raise invalid("Bo'lim topilmadi (faqat shu kurs ichida ko'chiriladi).", "moduleId")
        lesson.module, lesson.order = target, next_order(target.lessons.all())
    for name in ("title", "duration_min"):
        if name in data:
            setattr(lesson, name, data[name])
    new_type = data.get("type")
    if not lesson._state.adding and new_type and new_type != lesson.type:
        usage = lesson_usage([lesson])
        if usage:
            raise in_use("Darsni talabalar o'qigan — turini o'zgartirib bo'lmaydi.", usage)
        reset = True
    if new_type and new_type not in LessonType.values:
        raise invalid("Dars turi noto'g'ri.", "type")
    with transaction.atomic():
        if reset:
            _drop_material(lesson)
            if lesson.type == LessonType.ZOOM:
                lesson.live_sessions.all().delete()
        if new_type:
            lesson.type = new_type
        if lesson._state.adding:
            lesson.order = next_order(lesson.module.lessons.all())
        _full_clean(lesson, exclude=["module"])
        lesson.save()
        if reset and lesson.type == LessonType.ZOOM:      # yangi dars bo'lsa signal o'zi yaratadi
            from apps.learning.services import live

            live.ensure_for_lesson(lesson)
    return lesson, reset


def delete_lesson(lesson):
    usage = lesson_usage([lesson])
    if usage:
        raise in_use("Darsni talabalar o'qigan — o'chirib bo'lmaydi.", usage)
    lesson.delete()


# ── material (dars turiga qarab) ──

def _require_type(lesson, *types):
    if lesson.type not in types:
        raise ApiError("wrong_type", "Bu amal dars turiga mos emas.", status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                       type=lesson.type)


def _material_obj(model, lesson):
    return model.objects.filter(lesson=lesson).first() or model(lesson=lesson)


def save_material(lesson, data):
    """`PUT /lessons/{id}/material` — matn, PDF, slaydlar, jonli dars, video. Kichik test va topshiriq —
    alohida (`save_quiz`, `save_assignment`)."""
    kind = lesson.type
    with transaction.atomic():
        if kind == LessonType.TEXT:
            text = _material_obj(LessonText, lesson)
            text.body_html = data.get("body_html", text.body_html)
            text.read_min = data.get("read_min", text.read_min)
            if not (text.body_html or "").strip():
                raise invalid("Matn bo'sh.", "bodyHtml")
            _full_clean(text, exclude=["lesson"])
            text.save()
        elif kind == LessonType.PDF:
            pdf = _material_obj(LessonPdf, lesson)
            if data.get("media_id"):
                media = files.resolve(data["media_id"], [MediaKind.PDF])
                files.attach(media, pdf, "file")
                pdf.page_count = media.page_count or 0
            if not pdf.file:
                raise invalid("PDF faylni yuklang.", "mediaId")
            pdf.downloadable = data.get("downloadable", pdf.downloadable)
            pdf.save()
        elif kind == LessonType.SLIDES:
            _save_slides(lesson, data.get("slides") or [])
        elif kind == LessonType.ZOOM:
            zoom = _material_obj(LessonZoom, lesson)
            zoom.duration_min = data.get("duration_min", zoom.duration_min)
            zoom.agenda = data.get("agenda", zoom.agenda)
            _full_clean(zoom, exclude=["lesson"])
            zoom.save()
        elif kind == LessonType.ZOOM_VIDEO:
            _save_video(lesson, data)
        else:
            _require_type(lesson, LessonType.TEXT, LessonType.PDF, LessonType.SLIDES, LessonType.ZOOM,
                          LessonType.ZOOM_VIDEO)


def _save_slides(lesson, items):
    if not items:
        raise invalid("Kamida bitta slayd kerak.", "slides")
    existing = {str(slide.pk): slide for slide in lesson.slides.all()}
    keep = []
    for order, item in enumerate(items, start=1):
        slide = existing.get(str(item.get("id"))) if item.get("id") else None
        if item.get("id") and slide is None:
            raise invalid("Slayd topilmadi.", "slides")
        slide = slide or Slide(lesson=lesson)
        if item.get("media_id"):
            files.attach(files.resolve(item["media_id"], [MediaKind.IMAGE], "slides"), slide, "image")
        if not slide.image:
            raise invalid(f"{order}-slayd rasmi yuklanmagan.", "slides")
        slide.order, slide.note = order, item.get("note", slide.note) or ""
        slide.save()
        keep.append(slide.pk)
    lesson.slides.exclude(pk__in=keep).delete()


def _save_video(lesson, data):
    video = _material_obj(LessonVideo, lesson)
    if video._state.adding:                              # standart — Sozlamalardan
        video.min_watch_pct = siteconfig.get().video_min_watch_pct
    for name in ("source", "url", "duration_sec", "min_watch_pct", "no_seek"):
        if name in data:
            setattr(video, name, data[name])
    if data.get("media_id"):
        files.attach(files.resolve(data["media_id"], [MediaKind.VIDEO]), video, "file")
    if data.get("poster_media_id"):
        files.attach(files.resolve(data["poster_media_id"], [MediaKind.IMAGE], "posterMediaId"), video, "poster")
    elif "poster_media_id" in data and data["poster_media_id"] is None:
        video.poster = ""
    if video.source == VideoSource.URL:
        video.file = ""
    elif video.source == VideoSource.UPLOAD:
        video.url = ""
    if not video.duration_sec:
        raise invalid("Video uzunligini (soniya) kiriting.", "durationSec")
    _full_clean(video, exclude=["lesson"])
    video.save()


# ── kichik test ──

def _check_quiz_options(n, kind, options):
    correct = sum(1 for option in options if option.get("is_correct"))
    where = f"{n}-savol: "
    if kind == QuizQuestionKind.SHORT:
        if options:
            raise invalid(where + "qisqa javobli savolda variant bo'lmaydi.", "questions")
        return
    if len(options) < 2:
        raise invalid(where + "kamida ikkita variant kerak.", "questions")
    if kind == QuizQuestionKind.SINGLE and correct != 1:
        raise invalid(where + "bitta variant to'g'ri deb belgilanishi kerak.", "questions")
    if kind == QuizQuestionKind.MULTI and correct < 1:
        raise invalid(where + "kamida bitta variant to'g'ri deb belgilanishi kerak.", "questions")
    if kind == QuizQuestionKind.MATCH and any(not (option.get("match_key") or "").strip() for option in options):
        raise invalid(where + "moslashtirishda har variantning juftligi yozilishi kerak.", "questions")


def save_quiz(lesson, data):
    """Sozlamalar + savollar ro'yxati to'liq (`id` bilan — mavjudi yangilanadi, yo'q bo'lgani o'chadi).
    Id'lar saqlanib qoladi — talabalarning oldingi javoblari (id bo'yicha) buzilmaydi."""
    _require_type(lesson, LessonType.QUIZ)
    questions = data.get("questions") or []
    if not questions:
        raise invalid("Kamida bitta savol kerak.", "questions")
    for n, item in enumerate(questions, start=1):
        if not (item.get("text") or "").strip():
            raise invalid(f"{n}-savol matni bo'sh.", "questions")
        if item.get("kind") == QuizQuestionKind.SHORT and not (item.get("answer_text") or "").strip():
            raise invalid(f"{n}-savol: qisqa javob uchun to'g'ri javobni yozing.", "questions")
        _check_quiz_options(n, item.get("kind"), item.get("options") or [])
    with transaction.atomic():
        quiz = _material_obj(LessonQuiz, lesson)
        if quiz._state.adding:
            quiz.pass_score = siteconfig.get().quiz_pass_score
        for name in ("instructions", "pass_score", "show_answers", "retake"):
            if name in data:
                setattr(quiz, name, data[name])
        _full_clean(quiz, exclude=["lesson"])
        quiz.save()
        existing = {str(q.pk): q for q in quiz.questions.prefetch_related("options")}
        keep = []
        for order, item in enumerate(questions, start=1):
            question = existing.get(str(item.get("id"))) if item.get("id") else None
            question = question or QuizQuestion(quiz=quiz)
            question.order, question.kind, question.text = order, item["kind"], item["text"].strip()
            question.explain = item.get("explain") or ""
            question.answer_text = (item.get("answer_text") or "").strip()
            question.save()
            keep.append(question.pk)
            _save_options(question, item.get("options") or [], QuizOption,
                          lambda option, row: setattr(option, "match_key", (row.get("match_key") or "").strip()))
        quiz.questions.exclude(pk__in=keep).delete()
    return quiz


def _save_options(question, rows, model, extra=None):
    existing = {str(option.pk): option for option in question.options.all()}
    keep = []
    for order, row in enumerate(rows, start=1):
        option = existing.get(str(row.get("id"))) if row.get("id") else None
        option = option or model(question=question)
        option.order, option.text, option.is_correct = order, row["text"].strip(), bool(row.get("is_correct"))
        if extra:
            extra(option, row)
        option.save()
        keep.append(option.pk)
    question.options.exclude(pk__in=keep).delete()
    return keep


# ── topshiriq ──

def save_assignment(lesson, data):
    """Shart, darajalar, qismlar (har qismga ekspert bahosi va namuna fayllar). Javob berilgan qism
    o'chirilmaydi; darajalar ro'yxatidan ishlatilgan daraja olib tashlanmaydi."""
    from apps.learning.models import TaskAnswer

    _require_type(lesson, LessonType.TASK)
    parts = data.get("parts") or []
    if not parts:
        raise invalid("Kamida bitta qism kerak.", "parts")
    with transaction.atomic():
        assignment = _material_obj(LessonAssignment, lesson)
        for name in ("instructions", "needs_review", "max_file_mb"):
            if name in data:
                setattr(assignment, name, data[name])
        if "levels" in data:
            assignment.levels = ", ".join(level.strip() for level in data["levels"] if level.strip())
        _full_clean(assignment, exclude=["lesson"])
        levels = level_list(assignment.levels)
        assignment.save()
        existing = {str(part.pk): part for part in assignment.parts.all()}
        keep = []
        for order, item in enumerate(parts, start=1):
            part = existing.get(str(item.get("id"))) if item.get("id") else None
            if item.get("id") and part is None:
                raise invalid(f"{order}-qism topilmadi.", "parts")
            part = part or AssignmentPart(assignment=assignment)
            part.order, part.title = order, (item.get("title") or "").strip()
            part.instruction = item.get("instruction") or ""
            part.expert_level = item.get("expert_level") or ""
            if not part.title:
                raise invalid(f"{order}-qism nomi bo'sh.", "parts")
            if part.expert_level and part.expert_level not in levels:
                raise invalid(f"{order}-qism: ekspert bahosi darajalardan biri bo'lsin ({', '.join(levels)}).",
                              "parts")
            part.save()
            keep.append(part.pk)
            _save_part_media(part, item.get("media") or [], assignment.max_file_mb, order)
        removed = assignment.parts.exclude(pk__in=keep)
        answered = TaskAnswer.objects.filter(part__in=removed).count()
        if answered:
            raise in_use("Talabalar javob bergan qismni o'chirib bo'lmaydi.", {"task_answers": answered})
        used_levels = set(TaskAnswer.objects.filter(part__assignment=assignment).values_list("level", flat=True))
        if used_levels - set(levels):
            raise in_use("Talabalar tanlagan darajani ro'yxatdan olib bo'lmaydi.",
                         {"levels": sorted(used_levels - set(levels))})
        removed.delete()
    return assignment


UPLOAD_KIND = {PartMediaKind.AUDIO: MediaKind.AUDIO, PartMediaKind.VIDEO: MediaKind.VIDEO,
               PartMediaKind.IMAGE: MediaKind.IMAGE, PartMediaKind.FILE: MediaKind.FILE}
PART_KIND = {value: key for key, value in UPLOAD_KIND.items()}


def _save_part_media(part, rows, limit_mb, n):
    existing = {str(item.pk): item for item in part.media.all()}
    keep = []
    for order, row in enumerate(rows, start=1):
        item = existing.get(str(row.get("id"))) if row.get("id") else None
        if row.get("id") and item is None:
            raise invalid(f"{n}-qism: fayl topilmadi.", "parts")
        item = item or PartMedia(part=part)
        if row.get("media_id"):
            media = files.resolve(row["media_id"], list(PART_KIND), "parts")
            if limit_mb and media.size > limit_mb * 1024 * 1024:
                raise invalid(f"{n}-qism: fayl {limit_mb} MB dan katta bo'lmasin.", "parts")
            files.attach(media, item, "file")
            item.kind = PART_KIND[media.kind]
        if not item.file:
            raise invalid(f"{n}-qism: faylni yuklang.", "parts")
        item.order = order
        item.save()
        keep.append(item.pk)
    part.media.exclude(pk__in=keep).delete()
