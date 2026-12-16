"""Baholash: kichik test (QUIZ), topshiriq (TASK), bo'lim testi (Exam) — spets 5.5–5.7 +
foydalanuvchi qarorlari (2026-12-14):

- QUIZ: hamma savolga javob shart; server baholaydi; `pass_score` (standart 70%) dan past bo'lsa
  qayta yechadi. Kalit (`answerKey`) faqat o'tgach va `show_answers` bo'lsa — qayta yechishda ko'chirmasin.
- TASK: har qismga daraja (+ izoh); yuborilgach ekspert bahosi ko'rsatiladi; mentor qabul qiladi yoki
  qaytaradi (qaytarsa qayta yuboradi). Zanjir mentorni kutmaydi.
- Bo'lim testi: bankdan tasodifiy savollar, vaqt, `no_return`; urinish topshirilganda sarflanadi;
  siklda urinishlar tugasa bo'lim videolari/matn/PDF/slaydlari nollanadi — qayta ko'rgach yangi sikl.
  To'g'ri javoblar hech qachon qaytarilmaydi.
- Yakuniy imtihon (10b): o'sha `ExamAttempt` — test savollari (shu bank) va/yoki namunalar (`sample_ids`,
  baho `SampleRating`). Namuna: aniq — 1, bir pog'ona — `exam.near_points`, ko'p — 0. Har qism o'z o'tish
  bali bilan, hammasidan o'tish shart. Sikl yo'q — material nollanmaydi. Rasmiy baho talabaga qaytarilmaydi.

Holatlar `progress.recompute()` da hisoblanadi; bu yerda faqat amallar.
"""
import random
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import User
from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.courses.api.serializers import media_url
from apps.courses.models import ExamOption, ExamQuestion, ExamSample, LessonType, QuizQuestionKind

from ..models import (
    ExamAnswer, ExamAttempt, ExamGrant, LessonProgress, QuizSubmission, SampleRating, TaskAnswer, TaskStatus,
    TaskSubmission,
)
from . import activity, progress

GRACE = timedelta(seconds=10)        # tarmoq kechikishi: muddatdan keyin shuncha javob qabul qilinadi
REWATCH_TYPES = (LessonType.ZOOM_VIDEO, LessonType.TEXT, LessonType.PDF, LessonType.SLIDES)


def _error(code, message, http=status.HTTP_422_UNPROCESSABLE_ENTITY, **extra):
    return ApiError(code, message, status_code=http, **extra)


def _invalid(fields):
    return ApiError("validation_error", "Ma'lumotlar noto'g'ri.", status_code=status.HTTP_400_BAD_REQUEST,
                    fields=fields)


def _not_found(message="Topilmadi."):
    return ApiError("not_found", message, status_code=status.HTTP_404_NOT_FOUND)


def _typed_row(enrollment, lesson_id, kind):
    snap = progress.recompute(enrollment)
    row = progress._open_row(snap, lesson_id)
    if row.lesson.type != kind:
        raise _error("wrong_lesson_type", "Bu dars boshqa turdagi.")
    return snap, row


def ms(value):
    """Frontend (`newD`) vaqtni epoch millisekundda kutadi (deadline, submittedAt)."""
    return int(value.timestamp() * 1000) if value else None


# ================================================================ kichik test (QUIZ)

def _normalize(text):
    return "".join(str(text).lower().split())


def _quiz_questions(quiz):
    return list(quiz.questions.prefetch_related("options").all())


def _is_correct(question, value):
    options = list(question.options.all())
    if question.kind == QuizQuestionKind.SINGLE:
        right = next((str(o.pk) for o in options if o.is_correct), None)
        return str(value) == right
    if question.kind == QuizQuestionKind.MULTI:
        return {str(v) for v in value} == {str(o.pk) for o in options if o.is_correct}
    if question.kind == QuizQuestionKind.MATCH:
        return all(str(value.get(str(o.pk), "")).strip() == o.match_key.strip() for o in options)
    return _normalize(value) == _normalize(question.answer_text)        # SHORT


def _valid_shape(question, value):
    if question.kind == QuizQuestionKind.MULTI:
        return isinstance(value, list) and bool(value)
    if question.kind == QuizQuestionKind.MATCH:
        return isinstance(value, dict) and bool(value)
    return isinstance(value, (str, int)) and str(value).strip() != ""


def answer_key(questions):
    key = {}
    for q in questions:
        options = list(q.options.all())
        if q.kind == QuizQuestionKind.SINGLE:
            key[str(q.pk)] = next((str(o.pk) for o in options if o.is_correct), None)
        elif q.kind == QuizQuestionKind.MULTI:
            key[str(q.pk)] = [str(o.pk) for o in options if o.is_correct]
        elif q.kind == QuizQuestionKind.MATCH:
            key[str(q.pk)] = {str(o.pk): o.match_key for o in options}
        else:
            key[str(q.pk)] = q.answer_text
    return key


def quiz_result(submission, quiz=None, questions=None):
    body = {"correct": submission.correct, "total": submission.total, "score": submission.score,
            "passed": submission.passed, "wrong_question_ids": submission.wrong_question_ids,
            "submitted_at": ms(submission.created_at), "answer_key": None}
    if quiz is not None and submission.passed and quiz.show_answers:
        body["answer_key"] = answer_key(questions or _quiz_questions(quiz))
    return body


def quiz_view(enrollment, lesson_id):
    _, row = _typed_row(enrollment, lesson_id, LessonType.QUIZ)
    quiz = progress._material(row.lesson, "quiz")
    if quiz is None:
        raise _not_found("Kichik test hali kiritilmagan.")
    last = QuizSubmission.objects.filter(enrollment=enrollment, lesson=row.lesson).first()
    questions = []
    for q in _quiz_questions(quiz):
        options = [{"id": o.pk, "text": o.text} for o in q.options.all()]
        item = {"id": q.pk, "kind": q.kind, "text": q.text, "options": [] if q.kind == "short" else options}
        if q.kind == QuizQuestionKind.MATCH:
            item["keys"] = sorted({o.match_key for o in q.options.all()})
        questions.append(item)
    return {"lesson_id": row.lesson.pk, "instructions": quiz.instructions, "pass_score": quiz.pass_score,
            "retake": quiz.retake, "questions": questions,
            "last_result": quiz_result(last, quiz) if last else None}


def submit_quiz(enrollment, lesson_id, answers):
    _, row = _typed_row(enrollment, lesson_id, LessonType.QUIZ)
    quiz = progress._material(row.lesson, "quiz")
    if quiz is None:
        raise _not_found("Kichik test hali kiritilmagan.")
    passed_before = QuizSubmission.objects.filter(enrollment=enrollment, lesson=row.lesson, passed=True).first()
    if passed_before and not quiz.retake:
        return passed_before, quiz        # spets 5.5: retake=False — oldingi natija
    if not isinstance(answers, dict):
        raise _invalid({"answers": ["Javoblar {savolId: javob} ko'rinishida bo'lsin."]})
    questions = _quiz_questions(quiz)
    missing = [str(q.pk) for q in questions if not _valid_shape(q, answers.get(str(q.pk)))]
    if missing:
        raise _invalid({"answers": [f"Hamma savolga javob bering. Javobsiz: {len(missing)} ta."]})
    wrong = [str(q.pk) for q in questions if not _is_correct(q, answers[str(q.pk)])]
    total = len(questions)
    correct = total - len(wrong)
    score = round(100 * correct / total) if total else 100
    submission = QuizSubmission.objects.create(
        enrollment=enrollment, lesson=row.lesson, answers=answers, correct=correct, total=total, score=score,
        passed=score >= quiz.pass_score, wrong_question_ids=wrong,
    )
    return submission, quiz


# ================================================================ topshiriq (TASK)

def submission_body(submission, task):
    levels = task.level_list
    answers = list(submission.answers.select_related("part"))
    expert = {str(a.part_id): a.part.expert_level for a in answers}

    def diff(answer):
        if answer.level in levels and answer.part.expert_level in levels:
            return levels.index(answer.level) - levels.index(answer.part.expert_level)
        return None

    return {
        "lesson_id": submission.lesson_id, "status": submission.status,
        "ratings": {str(a.part_id): a.level for a in answers},
        "comments": {str(a.part_id): a.comment for a in answers if a.comment},
        "text": submission.text, "submitted_at": ms(submission.submitted_at),
        # ekspert bahosi — talaba o'z bahosini yuborgandan keyingina (ko'chirib bo'lmasin)
        "expert_ratings": expert,
        "difference": {str(a.part_id): diff(a) for a in answers},     # 0 — mos keldi, ±N — N daraja farq
        "mentor_comment": submission.mentor_comment, "reviewed_at": submission.reviewed_at,
    }


def task_view(enrollment, lesson_id):
    _, row = _typed_row(enrollment, lesson_id, LessonType.TASK)
    task = progress._material(row.lesson, "assignment")
    if task is None:
        raise _not_found("Topshiriq hali kiritilmagan.")
    submission = TaskSubmission.objects.filter(enrollment=enrollment, lesson=row.lesson).first()
    return task, submission


def submit_task(enrollment, lesson_id, ratings, comments=None, text=""):
    _, row = _typed_row(enrollment, lesson_id, LessonType.TASK)
    task = progress._material(row.lesson, "assignment")
    if task is None:
        raise _not_found("Topshiriq hali kiritilmagan.")
    comments = comments or {}
    if not isinstance(ratings, dict) or not isinstance(comments, dict):
        raise _invalid({"ratings": ["{qismId: daraja} ko'rinishida bo'lsin."]})
    parts = list(task.parts.all())
    levels = task.level_list
    bad = [str(p.pk) for p in parts if ratings.get(str(p.pk)) not in levels]
    if bad:
        raise _invalid({"ratings": [f"Har qismga darajani tanlang ({', '.join(levels)})."]})
    with transaction.atomic():
        User.objects.select_for_update().get(pk=enrollment.user_id)
        submission = TaskSubmission.objects.filter(enrollment=enrollment, lesson=row.lesson).first()
        if submission and submission.status != TaskStatus.RETURNED:
            raise _error("already_submitted", "Javob yuborilgan. Mentor qaytarsa qayta yuborasiz.",
                         http=status.HTTP_409_CONFLICT)
        now = timezone.now()
        if submission is None:
            submission = TaskSubmission(enrollment=enrollment, lesson=row.lesson)
        submission.status, submission.text, submission.submitted_at = TaskStatus.SUBMITTED, (text or "")[:5000], now
        submission.save()
        submission.answers.all().delete()
        TaskAnswer.objects.bulk_create([
            TaskAnswer(submission=submission, part=p, level=ratings[str(p.pk)],
                       comment=str(comments.get(str(p.pk), ""))[:2000]) for p in parts
        ])
    return submission, task


def review_task(submission, reviewer, accept, comment=""):
    """Mentor/admin: qabul qilish yoki qaytarish (qaytarishda izoh shart)."""
    if not accept and not comment.strip():
        raise ValueError("Qaytarishda izoh yozing — talaba nimani tuzatishini bilsin.")
    submission.status = TaskStatus.ACCEPTED if accept else TaskStatus.RETURNED
    submission.mentor_comment = comment.strip()
    submission.reviewed_by, submission.reviewed_at = reviewer, timezone.now()
    submission.save(update_fields=["status", "mentor_comment", "reviewed_by", "reviewed_at", "updated_at"])
    from apps.notifications.services import notify

    notify.task_reviewed(submission)
    return submission


# ================================================================ bo'lim testi (Exam)

def exam_of(snap, exam_id):
    state = snap.exam(exam_id) if is_uuid(exam_id) else None
    if state is None:
        raise _not_found("Bo'lim testi topilmadi.")
    return state


BLOCKERS = {
    progress.LOCKED: ("exam_locked", "Avval bo'limning hamma darslarini tugating."),
    progress.REVIEW: ("review_required", "Urinishlar tugadi: bo'lim materiallarini qayta ko'rib chiqing, "
                                         "keyin yana urinishlar beriladi."),
    progress.PASSED: ("exam_passed", "Bu testdan o'tgansiz."),
    progress.FAILED: ("course_ended", "Guruh tugagan: test qayta ochilmaydi."),
}


def access(state):
    if state.status == progress.AVAILABLE:
        return {"allowed": True, "reason": None, "message": None}
    code, message = BLOCKERS[state.status]
    return {"allowed": False, "reason": code, "message": message}


FINAL_BLOCKERS = {
    progress.LOCKED: ("final_locked", "Avval hamma darslar va bo'lim testlarini tugating."),
    progress.PASSED: ("exam_passed", "Yakuniy imtihondan o'tgansiz."),
}


def final_blocker(state, ended):
    if state.status == progress.FAILED:
        if ended:
            return "course_ended", "Guruh tugagan: yakuniy imtihon qayta ochilmaydi."
        return "attempts_exhausted", "Urinishlar tugadi: yakuniy imtihondan o'tolmadingiz."
    return FINAL_BLOCKERS[state.status]


def final_access(snap):
    state = snap.final
    if state.status == progress.AVAILABLE:
        return {"allowed": True, "reason": None, "message": None}
    code, message = final_blocker(state, snap.ended)
    return {"allowed": False, "reason": code, "message": message}


def final_of(snap):
    if snap.final is None:
        raise _not_found("Bu kursda yakuniy imtihon yo'q.")
    return snap.final


def start_attempt(enrollment, exam_id):
    """Bo'lim testi. Joriy urinish bo'lsa o'shani qaytaradi (sahifa yangilansa vaqt qayta boshlanmaydi)."""

    def pick(snap):
        state = exam_of(snap, exam_id)
        return state, (BLOCKERS[state.status] if state.status in BLOCKERS else None)

    return _start(enrollment, pick)


def start_final(enrollment):
    def pick(snap):
        state = final_of(snap)
        return state, (None if state.status == progress.AVAILABLE else final_blocker(state, snap.ended))

    return _start(enrollment, pick)


def _start(enrollment, pick):
    with transaction.atomic():
        User.objects.select_for_update().get(pk=enrollment.user_id)
        snap = progress.recompute(enrollment)
        state, blocker = pick(snap)
        if state.open_attempt:
            return state.open_attempt
        if state.status != progress.AVAILABLE:
            raise _error(*blocker)
        exam = state.exam
        test, samples = progress.final_parts(exam) if exam.is_final else (True, False)
        picked, order, sample_ids = [], {}, []
        if test:
            bank = list(ExamQuestion.objects.filter(exam=exam, active=True))
            picked = random.sample(bank, min(exam.question_count, len(bank)))
            if not exam.shuffle_questions:
                picked.sort(key=bank.index)
            for question in picked:
                ids = [str(pk) for pk in ExamOption.objects.filter(question=question).values_list("pk", flat=True)]
                if exam.shuffle_options:
                    random.shuffle(ids)
                order[str(question.pk)] = ids
        if samples:
            pool = [str(pk) for pk in ExamSample.objects.filter(exam=exam, active=True).values_list("pk", flat=True)]
            count = min(exam.sample_count or len(pool), len(pool))
            sample_ids = random.sample(pool, count)
            if not exam.shuffle_questions:
                sample_ids.sort(key=pool.index)
        now = timezone.now()
        try:
            with transaction.atomic():
                return ExamAttempt.objects.create(
                    enrollment=enrollment, exam=exam, cycle=state.cycle,
                    question_ids=[str(q.pk) for q in picked], option_order=order, sample_ids=sample_ids,
                    started_at=now, deadline=now + timedelta(minutes=exam.time_limit_min),
                )
        except IntegrityError:          # parallel so'rov ochib bo'ldi
            return ExamAttempt.objects.get(enrollment=enrollment, exam=exam, submitted_at__isnull=True)


def attempt_body(attempt, request=None):
    questions = {str(q.pk): q for q in ExamQuestion.objects.filter(pk__in=attempt.question_ids)}
    options = {str(o.pk): o for o in ExamOption.objects.filter(question_id__in=attempt.question_ids)}
    chosen = {str(a.question_id): str(a.option_id) for a in attempt.answers.all()}
    return {
        "id": attempt.pk, "quiz_id": attempt.exam_id, "course_id": attempt.enrollment.course_id,
        "deadline": ms(attempt.deadline), "submitted_at": ms(attempt.submitted_at),
        "no_return": attempt.exam.no_return, "cycle": attempt.cycle,
        "answers": chosen,
        "questions": [{"id": qid, "text": questions[qid].text,
                       "options": [{"id": oid, "text": options[oid].text}
                                   for oid in attempt.option_order.get(qid, []) if oid in options]}
                      for qid in attempt.question_ids if qid in questions],
    } | (_final_attempt(attempt, request) if attempt.exam.is_final else {})


def _final_attempt(attempt, request):
    exam = attempt.exam
    samples = {str(s.pk): s for s in ExamSample.objects.filter(pk__in=attempt.sample_ids).prefetch_related("media")}
    return {
        "kind": "final", "exam_id": exam.pk, "levels": exam.level_list,
        "ratings": {str(r.sample_id): r.level for r in attempt.ratings.all()},
        "samples": [{"id": sid, "title": samples[sid].title, "instruction": samples[sid].instruction,
                     "media": [{"kind": m.kind, "url": media_url(request, m.file)} for m in samples[sid].media.all()]}
                    for sid in attempt.sample_ids if sid in samples],
    }


def _my_attempt(user, attempt_id):
    if not is_uuid(attempt_id):
        raise _not_found("Urinish topilmadi.")
    attempt = (ExamAttempt.objects.select_for_update().select_related("exam", "enrollment")
               .filter(pk=attempt_id, enrollment__user=user).first())
    if attempt is None:
        raise _not_found("Urinish topilmadi.")
    activity.touch(attempt.enrollment_id)
    return attempt


def _close_if_overdue(user, attempt_id):
    with transaction.atomic():         # vaqti o'tgan bo'lsa avval yopamiz (xato bilan birga bekor bo'lmasin)
        attempt = _my_attempt(user, attempt_id)
        if attempt.submitted_at is None and timezone.now() > attempt.deadline + GRACE:
            grade(attempt, auto=True)
    if attempt.submitted_at:
        raise _error("attempt_closed", "Urinish yakunlangan.", http=status.HTTP_409_CONFLICT)


def answer(user, attempt_id, question_id, option_id):
    _close_if_overdue(user, attempt_id)
    with transaction.atomic():
        attempt = _my_attempt(user, attempt_id)
        if attempt.submitted_at:
            raise _error("attempt_closed", "Urinish yakunlangan.", http=status.HTTP_409_CONFLICT)
        if str(question_id) not in attempt.question_ids:
            raise _not_found("Savol bu urinishda yo'q.")
        if str(option_id) not in attempt.option_order.get(str(question_id), []):
            raise _invalid({"option_id": ["Variant bu savolga tegishli emas."]})
        existing = ExamAnswer.objects.filter(attempt=attempt, question_id=question_id).first()
        if existing and attempt.exam.no_return:
            raise _error("answer_locked", "Javob berilgan savolga qaytib bo'lmaydi.", http=status.HTTP_409_CONFLICT)
        if existing:
            existing.option_id = option_id
            existing.save(update_fields=["option", "answered_at"])
        else:
            ExamAnswer.objects.create(attempt=attempt, question_id=question_id, option_id=option_id)
    return attempt


def rate(user, attempt_id, sample_id, level):
    """Yakuniy imtihon: namunaga daraja."""
    _close_if_overdue(user, attempt_id)
    with transaction.atomic():
        attempt = _my_attempt(user, attempt_id)
        if attempt.submitted_at:
            raise _error("attempt_closed", "Urinish yakunlangan.", http=status.HTTP_409_CONFLICT)
        if str(sample_id) not in attempt.sample_ids:
            raise _not_found("Namuna bu urinishda yo'q.")
        levels = attempt.exam.level_list
        if level not in levels:
            raise _invalid({"level": [f"Darajalardan biri: {', '.join(levels)}."]})
        existing = SampleRating.objects.filter(attempt=attempt, sample_id=sample_id).first()
        if existing and attempt.exam.no_return:
            raise _error("answer_locked", "Baholangan namunaga qaytib bo'lmaydi.", http=status.HTTP_409_CONFLICT)
        if existing:
            existing.level = level
            existing.save(update_fields=["level", "answered_at"])
        else:
            SampleRating.objects.create(attempt=attempt, sample_id=sample_id, level=level)
    return attempt


def sample_points(level, expert, levels, near):
    """Aniq mos — 1, bir pog'ona farq — `near`, undan ko'p (yoki baholanmagan) — 0."""
    if level not in levels or expert not in levels:
        return Decimal(0)
    diff = abs(levels.index(level) - levels.index(expert))
    return Decimal(1) if diff == 0 else Decimal(near) if diff == 1 else Decimal(0)


def percent(points, total):
    return int((Decimal(100) * points / total).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if total else 0


def grade(attempt, auto=False):
    """Baholaydi va yopadi. Bo'lim testida sikl tugasa — bo'lim materiallari nollanadi."""
    exam = attempt.exam
    fields = ["passed", "submitted_at", "auto_submitted", "updated_at"]
    passed = True
    if attempt.question_ids or not attempt.sample_ids:          # test qismi
        correct_ids = {str(qid) for qid in ExamAnswer.objects.filter(attempt=attempt, option__is_correct=True)
                       .values_list("question_id", flat=True)}
        total = len(attempt.question_ids)
        correct = sum(1 for qid in attempt.question_ids if qid in correct_ids)
        attempt.correct, attempt.total = correct, total
        attempt.score = round(100 * correct / total) if total else 0
        passed = attempt.score >= exam.pass_score
        fields += ["correct", "total", "score"]
    if attempt.sample_ids:                                      # namunalar qismi (yakuniy imtihon)
        levels = exam.level_list
        expert = {str(pk): level for pk, level in
                  ExamSample.objects.filter(pk__in=attempt.sample_ids).values_list("pk", "expert_level")}
        given = {str(r.sample_id): r.level for r in SampleRating.objects.filter(attempt=attempt)}
        points = sum((sample_points(given.get(sid), expert.get(sid), levels, exam.near_points)
                      for sid in attempt.sample_ids), Decimal(0))
        attempt.sample_points, attempt.sample_total = points, len(attempt.sample_ids)
        attempt.sample_score = percent(points, attempt.sample_total)
        passed = passed and attempt.sample_score >= exam.sample_pass_score
        fields += ["sample_points", "sample_total", "sample_score"]
    attempt.passed = passed
    attempt.submitted_at, attempt.auto_submitted = timezone.now(), auto
    attempt.save(update_fields=fields)
    if not attempt.passed and not exam.is_final:
        used = ExamAttempt.objects.filter(enrollment_id=attempt.enrollment_id, exam_id=attempt.exam_id,
                                          cycle=attempt.cycle, submitted_at__isnull=False).count()
        extra = sum(ExamGrant.objects.filter(enrollment_id=attempt.enrollment_id, exam_id=attempt.exam_id,
                                             cycle=attempt.cycle).values_list("extra", flat=True))
        if used >= attempt.exam.attempts + extra and not progress.ended(attempt.enrollment):
            reset_module(attempt.enrollment, attempt.exam.module_id)
    return attempt


def reset_module(enrollment, module_id):
    """Qayta ko'rish sikli: video, matn, PDF, slaydlar noldan (kichik test, topshiriq, jonli dars qoladi).
    `opened_at` qoladi — darslar yopilmaydi, istalgan tartibda qayta ko'riladi."""
    return LessonProgress.objects.filter(
        enrollment=enrollment, lesson__module_id=module_id, lesson__type__in=REWATCH_TYPES,
    ).update(completed_at=None, watched_seconds=0, last_progress_at=None, pages_viewed=0, slides_viewed=0,
             read_at=None, updated_at=timezone.now())


def close_overdue(enrollment):
    """Vaqti (+GRACE) tugagan ochiq urinishlarni yopadi."""
    overdue = ExamAttempt.objects.filter(enrollment=enrollment, submitted_at__isnull=True,
                                         deadline__lt=timezone.now() - GRACE).select_related("exam", "enrollment")
    for attempt in overdue:
        with transaction.atomic():
            locked = ExamAttempt.objects.select_for_update().select_related("exam", "enrollment").get(pk=attempt.pk)
            if locked.submitted_at is None:
                grade(locked, auto=True)


def submit(user, attempt_id):
    with transaction.atomic():
        attempt = _my_attempt(user, attempt_id)
        if attempt.submitted_at is None:
            grade(attempt, auto=timezone.now() > attempt.deadline + GRACE)
    return attempt


def result_body(attempt, enrollment):
    snap = progress.recompute(enrollment)
    if attempt.exam.is_final:
        return final_result(attempt, snap)
    state = snap.exam(attempt.exam_id)
    correct_ids = {str(qid) for qid in ExamAnswer.objects.filter(attempt=attempt, option__is_correct=True)
                   .values_list("question_id", flat=True)}
    return {
        "quiz_id": attempt.exam_id, "correct": attempt.correct, "total": attempt.total, "score": attempt.score,
        "passed": attempt.passed,
        "wrong_question_ids": [qid for qid in attempt.question_ids if qid not in correct_ids],
        "attempts_left": state.attempts_left if state else 0,
        "review_required": bool(state and state.status == progress.REVIEW),
        "course_suspended": bool(state and state.status == progress.FAILED),
        "next_lesson_id": snap.next_lesson_id if attempt.passed else None,
        "cycle": attempt.cycle, "auto_submitted": attempt.auto_submitted,
    }


def last_attempt(enrollment, exam_id):
    return (ExamAttempt.objects.filter(enrollment=enrollment, exam_id=exam_id, submitted_at__isnull=False)
            .select_related("exam").order_by("-submitted_at").first())


def final_result(attempt, snap):
    """Yakuniy imtihon natijasi: qismlar bo'yicha ball va o'tdi/o'tmadi (rasmiy baholar qaytarilmaydi)."""
    exam, state = attempt.exam, snap.final
    test = samples = None
    if attempt.question_ids:
        test = {"correct": attempt.correct, "total": attempt.total, "score": attempt.score,
                "pass_score": exam.pass_score, "passed": (attempt.score or 0) >= exam.pass_score}
    if attempt.sample_ids:
        samples = {"points": float(attempt.sample_points or 0), "total": attempt.sample_total,
                   "score": attempt.sample_score, "pass_score": exam.sample_pass_score,
                   "passed": (attempt.sample_score or 0) >= exam.sample_pass_score}
    return {
        "exam_id": exam.pk, "kind": "final", "passed": attempt.passed, "test": test, "samples": samples,
        "attempts_left": state.attempts_left if state else 0,
        "failed": bool(state and state.status == progress.FAILED),
        "submitted_at": ms(attempt.submitted_at), "auto_submitted": attempt.auto_submitted,
    }
