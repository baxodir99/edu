"""O'qish javoblari. Shakl — frontend (`newD`) `entities/enrollment/model/types.ts` dagi
`Enrollment` / `LessonState` / `ExamState` + yangi maydonlar (docs/API.md, 7a-bosqich).

Hech qachon javob kalitlari (`is_correct`, `match_key`, `answer_text`, `expert_level`) chiqmaydi.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.courses.api.serializers import media_url
from apps.courses.models import LessonType, VideoSource
from apps.siteconfig.services import config as siteconfig

from ..services.progress import COMPLETED, _material, required_seconds


def lesson_state(row):
    progress, lesson = row.progress, row.lesson
    return {
        "lesson_id": lesson.pk,
        "module_id": row.module.pk,
        "type": lesson.type,
        "status": row.state,
        "watched_seconds": progress.watched_seconds,
        "video_completed": lesson.type == LessonType.ZOOM_VIDEO and row.done,
        # frontenddagi ma'nosi: video bo'lmagan qadam bajarilgan
        "task_done": lesson.type != LessonType.ZOOM_VIDEO and row.done,
        "pages_viewed": progress.pages_viewed,
        "slides_viewed": progress.slides_viewed,
    }


def exam_state(state):
    return {
        "exam_id": state.exam.pk,
        "module_id": state.module_id,
        "status": state.status,          # locked | available | review | passed | failed
        "attempts_used": state.attempts_used,
        "attempts_allowed": state.attempts_allowed,
        "attempts_left": state.attempts_left,
        "cycle": state.cycle,
        "best_score": state.best_score,
        "in_progress": state.open_attempt is not None,
    }


def quiz_body(state, attempt_body=None):
    """`newD` dagi `Quiz`. Savollar har urinishda bankdan tasodifiy — shuning uchun faqat joriy
    urinishniki (urinish yo'q bo'lsa bo'sh)."""
    exam = state.exam
    return {
        "id": exam.pk, "kind": "exam", "title": exam.title or exam.module.title,
        "questions": attempt_body["questions"] if attempt_body else [],
        "time_limit": exam.time_limit_min * 60, "pass_score": exam.pass_score,
        "attempts_allowed": state.attempts_allowed, "attempts_used": state.attempts_used,
        "attempts_left": state.attempts_left, "cycle": state.cycle, "status": state.status,
        "question_count": exam.question_count, "no_return": exam.no_return,
    }


def final_state(state):
    """Kurs ro'yxatidagi qisqa holat (`enrollment.finalExam`); kursda yakuniy imtihon bo'lmasa `null`."""
    if state is None:
        return None
    return {
        "exam_id": state.exam.pk,
        "status": state.status,          # locked | available | passed | failed
        "attempts_used": state.attempts_used,
        "attempts_allowed": state.attempts_allowed,
        "attempts_left": state.attempts_left,
        "in_progress": state.open_attempt is not None,
    }


def final_body(snap, access, last_result=None):
    """`GET /courses/{id}/final-exam`: qismlar, qoidalar, holat. Savollar/namunalar — faqat urinishda."""
    from ..services.progress import final_parts

    state = snap.final
    exam = state.exam
    test, samples = final_parts(exam)
    return {
        "id": exam.pk, "kind": "final", "title": exam.title or "Yakuniy imtihon",
        **final_state(state), "access": access,
        "time_limit": exam.time_limit_min * 60, "no_return": exam.no_return,
        "test": {"question_count": min(exam.question_count, exam.active_questions),
                 "pass_score": exam.pass_score} if test else None,
        "samples": {"count": min(exam.sample_count or exam.active_samples, exam.active_samples),
                    "pass_score": exam.sample_pass_score, "levels": exam.level_list,
                    "exact_points": 1, "near_points": float(exam.near_points)} if samples else None,
        "last_result": last_result,
    }


def group_info(group):
    if group is None:
        return None
    return {
        "id": group.pk,
        "title": group.title,
        "starts_on": group.starts_on,
        "ends_on": group.ends_on,
        "mentors": [user.full_name for user in group.mentors.all()],
    }


def enrollment_body(snap):
    enrollment = snap.enrollment
    done = sum(1 for row in snap.rows if row.state == COMPLETED)
    return {
        "course_id": enrollment.course_id,
        "course": enrollment.course.title,
        "status": enrollment.status,
        "started": snap.started,
        "group": group_info(enrollment.group),
        "progress": round(100 * done / len(snap.rows)) if snap.rows else 0,
        "next_lesson_id": snap.next_lesson_id,
        "lessons": [lesson_state(row) for row in snap.rows],
        "exams": [exam_state(state) for state in snap.exams],
        "final_exam": final_state(snap.final),
        "certificate": certificate_state(enrollment),
    }


def certificate_state(enrollment):
    """Sertifikat qarori (10a): `issued` — sertifikat bor; `denied` — "o'qidingiz, lekin o'tolmadingiz";
    `null` — hali qaror yo'q (tekin kursda doim `null`)."""
    decision = enrollment.certificate_decision or None
    certificate = (enrollment.certificates.filter(revoked_at__isnull=True).first()
                   if decision == "issued" else None)
    return {"decision": decision, "id": certificate and certificate.pk,
            "number": certificate and certificate.display_number,
            "issued_on": certificate and certificate.issued_on}


def _file(request, field):
    return media_url(request, field) if field else None


def material_body(request, snap, row):
    """Dars materiali turiga qarab."""
    lesson = row.lesson
    kind = lesson.type
    body = {"lesson_id": lesson.pk, "type": kind, "title": lesson.title, "status": row.state, "content": None}
    if kind == LessonType.TEXT:
        text = _material(lesson, "text")
        body["content"] = text and {"body_html": text.body_html, "read_min": text.read_min}
    elif kind == LessonType.PDF:
        pdf = _material(lesson, "pdf")
        body["content"] = pdf and {"url": _file(request, pdf.file), "page_count": pdf.page_count,
                                   "downloadable": pdf.downloadable}
    elif kind == LessonType.SLIDES:
        body["content"] = {"slides": [{"id": slide.pk, "image": _file(request, slide.image), "note": slide.note}
                                      for slide in lesson.slides.all()]}
    elif kind == LessonType.ZOOM_VIDEO:
        video = _material(lesson, "video")
        body["content"] = video and {
            "url": _file(request, video.file) if video.source == VideoSource.UPLOAD else video.url,
            "poster": _file(request, video.poster), "duration_sec": video.duration_sec,
            "min_watch_pct": video.min_watch_pct, "required_seconds": required_seconds(video),
            "no_seek": video.no_seek,
        }
    elif kind == LessonType.ZOOM:
        body["content"] = _live(lesson, snap)
    elif kind == LessonType.QUIZ:
        quiz = _material(lesson, "quiz")
        body["content"] = quiz and {"instructions": quiz.instructions, "question_count": quiz.questions.count()}
    elif kind == LessonType.TASK:
        task = _material(lesson, "assignment")
        body["content"] = task and {
            "instructions": task.instructions, "levels": task.level_list, "max_file_mb": task.max_file_mb,
            "parts": [{"id": part.pk, "title": part.title, "instruction": part.instruction,
                       "media": [{"kind": m.kind, "url": _file(request, m.file)} for m in part.media.all()]}
                      for part in task.parts.all()],
        }
    return body


def _live(lesson, snap):
    zoom = _material(lesson, "zoom")
    body = {"duration_min": zoom.duration_min if zoom else lesson.duration_min,
            "agenda": zoom.agenda if zoom else "",
            "starts_at": None, "join_url": None, "held": lesson.pk in snap.held, "recording_url": None}
    group_id = snap.enrollment.group_id
    session = lesson.live_sessions.filter(group_id=group_id).first() if group_id else None
    if session:
        # boshqa endpointlardagidek +05:00
        body["starts_at"] = (serializers.DateTimeField().to_representation(session.starts_at)
                             if session.starts_at else None)
        # havola dars o'tkazilguncha (yozuv — keyin); Sozlamalarda vaqt berilsa — boshlanishidan N daqiqa oldin
        before = siteconfig.get().live_link_before_min
        early = before and (not session.starts_at or timezone.now() < session.starts_at - timedelta(minutes=before))
        body["join_url"] = session.join_url or None if not (session.is_held or early) else None
        body["recording_url"] = session.recording_url or None
    return body


class ProgressInput(serializers.Serializer):
    watched_seconds = serializers.IntegerField(min_value=0, required=False)
    duration = serializers.FloatField(required=False, help_text="Qabul qilinadi, lekin ishlatilmaydi — "
                                                                  "uzunlik serverdan olinadi.")
    pages_viewed = serializers.IntegerField(min_value=1, required=False)
    slides_viewed = serializers.IntegerField(min_value=1, required=False)


class AnswersInput(serializers.Serializer):
    answers = serializers.DictField(help_text="{savolId: javob}: single — optionId, multi — [optionId], "
                                              "match — {optionId: kalit}, short — matn.")


class TaskInput(serializers.Serializer):
    ratings = serializers.DictField(child=serializers.CharField(), help_text="{qismId: daraja}")
    comments = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False)
    text = serializers.CharField(required=False, allow_blank=True, max_length=5000)


class OptionInput(serializers.Serializer):
    option_id = serializers.UUIDField()


class LevelInput(serializers.Serializer):
    level = serializers.CharField(max_length=10)
