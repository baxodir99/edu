"""`seed_demo` uchun: davom etayotgan guruhdagi talaba 1-bo'limni o'tgan holat —
admin'da topshiriqni tekshirish, qatnashuv va test urinishlarini ko'rish uchun.

Hammasi servislar orqali (zanjir qoidalari buzilmaydi).
"""
from django.utils import timezone

from apps.courses.models import LessonType

from .models import Attendance, Enrollment, LessonProgress
from .services import assessments, progress


def _finish(enrollment, row):
    lesson, now = row.lesson, timezone.now()
    kind = lesson.type
    values = {}
    if kind == LessonType.ZOOM_VIDEO:
        video = progress._material(lesson, "video")
        values["watched_seconds"] = video.duration_sec if video else 0
    elif kind == LessonType.PDF:
        pdf = progress._material(lesson, "pdf")
        values["pages_viewed"] = pdf.page_count if pdf else 0
    elif kind == LessonType.SLIDES:
        values["slides_viewed"] = lesson.slide_total
    elif kind == LessonType.TEXT:
        values["read_at"] = now
    elif kind == LessonType.QUIZ:
        quiz = progress._material(lesson, "quiz")
        if quiz:
            assessments.submit_quiz(enrollment, lesson.pk, assessments.answer_key(assessments._quiz_questions(quiz)))
        return
    elif kind == LessonType.TASK:
        task = progress._material(lesson, "assignment")
        if task:
            levels = task.level_list
            ratings = {}
            for n, part in enumerate(task.parts.all()):     # ba'zisi ekspert bilan mos, ba'zisi bir daraja past
                index = levels.index(part.expert_level) if part.expert_level in levels else 0
                ratings[str(part.pk)] = levels[max(index - n % 2, 0)]
            assessments.submit_task(enrollment, lesson.pk, ratings, text="Namuna javob: baholash mezonlari bo'yicha.")
        return
    if values:
        LessonProgress.objects.update_or_create(enrollment=enrollment, lesson=lesson,
                                                defaults={**values, "opened_at": now})


def seed():
    """Davom etayotgan guruhdagi to'lagan talaba: 1-bo'lim darslari va bitta yiqilgan urinish."""
    enrollment = (Enrollment.objects.filter(group__title__contains="davom etmoqda")
                  .select_related("course", "group").first())
    if enrollment is None:
        return None
    # o'tkazilgan jonli darsda qatnashgan (mentor belgilagan)
    for session in enrollment.group.live_sessions.filter(held_at__isnull=False):
        Attendance.objects.update_or_create(session=session, enrollment=enrollment,
                                            defaults={"attended": True, "minutes": 88, "marked_by": session.held_by})
    first_module = None
    while True:
        snap = progress.recompute(enrollment)
        row = next((r for r in snap.rows if r.state == progress.CURRENT), None)
        first_module = first_module or (snap.rows[0].module.pk if snap.rows else None)
        if row is None or row.module.pk != first_module or row.lesson.type == LessonType.ZOOM:
            break
        _finish(enrollment, row)
    state = next((e for e in progress.recompute(enrollment).exams if e.module_id == first_module), None)
    if state and state.status == progress.AVAILABLE:
        attempt = assessments.start_attempt(enrollment, state.exam.pk)
        from apps.courses.models import ExamOption
        from .models import ExamAnswer
        for n, qid in enumerate(attempt.question_ids):          # yarmi to'g'ri — o'tolmaydi
            option = ExamOption.objects.filter(question_id=qid, is_correct=n % 3 == 0).first()
            ExamAnswer.objects.create(attempt=attempt, question_id=qid, option=option)
        assessments.grade(attempt)
    return enrollment
