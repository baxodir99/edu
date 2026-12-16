"""O'qish zanjiri: darslar holati, progress, "O'qib chiqdim".

Holat FAQAT `recompute()` da hisoblanadi (spets 5.3) — frontend hech narsani o'zi ochmaydi.

Qoidalar (foydalanuvchi qarorlari, 2026-12-14):
- pullik guruhda hech narsa guruh boshlanish sanasidan (`starts_on`) oldin ochilmaydi; tekin kursda darhol;
- darslar qat'iy ketma-ket: oldingisi bajarilmaguncha keyingisi yopiq (`LESSON_LOCKED`);
- keyingi bo'lim — oldingi bo'limning hamma darsi bajarilib, bo'lim testi o'tilgach;
- jonli dars (ZOOM) — guruhda mentor/admin "O'tkazildi" bosgach hamma uchun bajarilgan;
- bir marta ochilgan dars qayta yopilmaydi (`opened_at`), bajarilgani bajarilgan bo'lib qoladi
  (`completed_at`) — kurs o'rtasida o'zgartirilsa ham talaba orqaga tushmaydi.

- kichik test (QUIZ) — o'tish balidan yuqori natija; topshiriq (TASK) — javob yuborilgan (mentorni kutmaydi);
- bo'lim testi: siklda `exam.attempts` ta urinish (+ admin bergan qo'shimcha, `ExamGrant`); tugasa bo'lim
  videolari/matn/PDF/slaydlari nollanadi (`assessments.reset_module`), qayta ko'rilgach yangi sikl. Guruh
  tugagach (`ends_on`) qayta ochilmaydi — o'tilmagan test `failed`, o'qish `suspended` ("o'tolmadingiz"),
  agar admin qo'shimcha urinish bermagan bo'lsa.
- yakuniy imtihon (10b, kursda bo'lsa): hamma darslar va bo'lim testlari o'tilgach ochiladi; qayta ko'rish sikli
  yo'q — urinishlar tugasa `failed` ("o'tolmadi"), admin qo'shimcha urinish beradi. O'tilmaguncha o'qish
  `completed` bo'lmaydi.
"""
import math
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.courses.models import Exam, Lesson, LessonType, Module

from ..models import (
    Enrollment, EnrollmentStatus, ExamAttempt, ExamGrant, LessonProgress, LiveSession, QuizSubmission,
    TaskSubmission,
)
from . import activity

LOCKED, CURRENT, COMPLETED = "locked", "current", "completed"
TIME_TOLERANCE = 2          # soniya: video so'rovlari orasidagi chidamlilik (spets 5.4)
FIRST_PING = 15             # birinchi video so'rovida ruxsat etilgan o'sish (klient har 10 s yuboradi)
MATERIAL_RELATIONS = ("text", "pdf", "zoom", "video", "quiz", "assignment")


def _locked(message="Bu dars hali yopiq: oldingi darslarni tugating."):
    return ApiError("lesson_locked", message, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)


def _unprocessable(code, message):
    return ApiError(code, message, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)


def find_enrollment(user, course_id):
    """Talabaning shu kursdagi oxirgi o'qishi."""
    enrollment = None
    if is_uuid(course_id):
        enrollment = (Enrollment.objects.filter(user=user, course_id=course_id)
                      .select_related("course", "group").order_by("-created_at").first())
    if enrollment is None:
        raise ApiError("not_enrolled", "Siz bu kursda o'qimaysiz.", status_code=status.HTTP_404_NOT_FOUND)
    activity.touch(enrollment.pk)
    return enrollment


def course_modules(course_id):
    lessons = (Lesson.objects.select_related(*MATERIAL_RELATIONS)
               .annotate(slide_total=Count("slides")).order_by("order", "created_at"))
    return list(
        Module.objects.filter(course_id=course_id).order_by("order", "created_at")
        .select_related("exam")
        .annotate(active_questions=Count("exam__bank", filter=Q(exam__bank__active=True)))
        .prefetch_related(Prefetch("lessons", queryset=lessons))
    )


def course_final(course_id):
    """Kursning yakuniy imtihoni (faol savol/namuna sonlari bilan) yoki None."""
    return (Exam.objects.filter(course_id=course_id)
            .annotate(active_questions=Count("bank", filter=Q(bank__active=True), distinct=True),
                      active_samples=Count("samples", filter=Q(samples__active=True), distinct=True))
            .first())


def final_parts(exam):
    """Urinishga tushadigan qismlar: (test, namunalar). Bo'sh qism (faol savol/namuna yo'q) tashlanadi."""
    return (exam.has_test and exam.active_questions > 0, exam.has_samples and exam.active_samples > 0)


def required_seconds(video):
    return math.ceil(video.duration_sec * video.min_watch_pct / 100)


def _material(lesson, name):
    try:
        return getattr(lesson, name)
    except Exception:  # noqa: BLE001 — RelatedObjectDoesNotExist: material kiritilmagan
        return None


def is_done(enrollment, lesson, progress, ctx):
    """Dars sharti bajarilganmi (spets 5.3 jadvali, foydalanuvchi qarorlari bilan).

    Material kiritilmagan bo'lsa dars to'smaydi — kontent xatosi talabalarni to'xtatmasin.
    """
    kind = lesson.type
    if kind == LessonType.TEXT:
        return progress.read_at is not None
    if kind == LessonType.PDF:
        pdf = _material(lesson, "pdf")
        return pdf is None or progress.pages_viewed >= max(pdf.page_count, 1)
    if kind == LessonType.SLIDES:
        return progress.slides_viewed >= lesson.slide_total
    if kind == LessonType.ZOOM_VIDEO:
        video = _material(lesson, "video")
        return video is None or progress.watched_seconds >= required_seconds(video)
    if kind == LessonType.ZOOM:
        return enrollment.group_id is None or lesson.pk in ctx.held
    if kind == LessonType.QUIZ:
        return lesson.pk in ctx.quiz_passed
    if kind == LessonType.TASK:
        return lesson.pk in ctx.task_sent
    return False


AVAILABLE, PASSED, FAILED, REVIEW = "available", "passed", "failed", "review"


@dataclass
class ExamState:
    exam: object
    module_id: object
    status: str = LOCKED            # locked | available | review | passed | failed
    cycle: int = 1                  # keyingi/joriy urinish sikli
    attempts_used: int = 0          # shu siklda topshirilgan
    extra: int = 0                  # shu siklda admin bergan qo'shimcha urinishlar
    best_score: int | None = None
    open_attempt: object = None

    @property
    def passed(self):
        return self.status == PASSED

    @property
    def attempts_allowed(self):
        return self.exam.attempts + self.extra

    @property
    def attempts_left(self):
        return max(self.attempts_allowed - self.attempts_used, 0)


def exam_state(exam, attempts, module_ready, ended, grants=None):
    """Bo'lim testi holati urinishlar tarixidan. `grants` — {sikl: qo'shimcha urinishlar soni}.

    - o'tgan urinish bor → passed;
    - guruh tugagan → failed (qayta ochilmaydi), qo'shimcha urinish qolgan bo'lsa — available;
    - siklda urinishlar tugagan: bo'lim qayta ko'rilmagan → review, ko'rilgan → yangi sikl (available);
    - asosiy urinishlar tugab, qo'shimchasi qolgan → available (bo'lim darslari avval bajarilgan);
    - bo'lim darslari tugamagan → locked.
    """
    grants = grants or {}
    state = ExamState(exam=exam, module_id=exam.module_id)
    done = [a for a in attempts if a.submitted_at]
    state.open_attempt = next((a for a in attempts if a.submitted_at is None), None)
    state.best_score = max((a.score for a in done), default=None)
    cycle = max((a.cycle for a in attempts), default=1)
    used = sum(1 for a in done if a.cycle == cycle)
    state.cycle, state.attempts_used, state.extra = cycle, used, grants.get(cycle, 0)
    spent = used >= state.attempts_allowed and state.open_attempt is None
    if any(a.passed for a in done):
        state.status = PASSED
    elif ended:                     # ochiq urinish ham faqat qo'shimcha urinish bilan davom etadi
        state.status = AVAILABLE if state.extra and not spent else FAILED
    elif state.open_attempt:
        state.status = AVAILABLE
    elif not module_ready and state.extra and used >= exam.attempts and not spent:
        state.status = AVAILABLE
    elif not module_ready:
        state.status = REVIEW if spent else LOCKED
    elif spent:                     # qayta ko'rildi — yangi sikl
        state.status, state.cycle, state.attempts_used = AVAILABLE, cycle + 1, 0
        state.extra = grants.get(cycle + 1, 0)
    else:
        state.status = AVAILABLE
    return state


def final_state(exam, attempts, ready, ended, grants=None):
    """Yakuniy imtihon holati: passed / available / locked (darslar yoki bo'lim testlari qolgan) /
    failed (urinishlar tugagan yoki guruh tugagan; admin qo'shimcha urinish bersa — yana available).
    Sikl yo'q (doim 1): `grants` ning hamma qiymatlari qo'shiladi."""
    state = ExamState(exam=exam, module_id=None)
    done = [a for a in attempts if a.submitted_at]
    state.open_attempt = next((a for a in attempts if a.submitted_at is None), None)
    state.attempts_used, state.extra = len(done), sum((grants or {}).values())
    spent = state.attempts_used >= state.attempts_allowed and state.open_attempt is None
    if any(a.passed for a in done):
        state.status = PASSED
    elif state.open_attempt:
        state.status = AVAILABLE
    elif not ready:                 # guruh tugagan bo'lsa ham: o'qish baribir `suspended` bo'ladi
        state.status = LOCKED
    elif spent or (ended and not state.extra):
        state.status = FAILED
    else:
        state.status = AVAILABLE
    return state


def _exam_state(snap, module, module_ready):
    """Bankda faol savol bo'lmasa test zanjirni to'smaydi (None)."""
    exam = getattr(module, "exam", None) if module.active_questions else None
    if exam is None:
        return None
    return exam_state(exam, snap.attempts.get(exam.pk, []), module_ready, snap.ended, snap.grants.get(exam.pk))


@dataclass
class Row:
    lesson: object
    module: object
    progress: object
    state: str
    done: bool


@dataclass
class Snapshot:
    enrollment: object
    started: bool
    ended: bool = False
    rows: list = field(default_factory=list)
    exams: list = field(default_factory=list)
    held: set = field(default_factory=set)
    quiz_passed: set = field(default_factory=set)
    task_sent: set = field(default_factory=set)
    attempts: dict = field(default_factory=dict)
    grants: dict = field(default_factory=dict)          # {exam_id: {sikl: qo'shimcha}}
    final: object = None                                # yakuniy imtihon holati (ExamState) yoki None

    def exam(self, exam_id):
        for state in self.exams:
            if str(state.exam.pk) == str(exam_id):
                return state
        return None

    def row(self, lesson_id):
        if is_uuid(lesson_id):
            for row in self.rows:
                if str(row.lesson.pk) == str(lesson_id):
                    return row
        raise ApiError("not_found", "Dars topilmadi.", status_code=status.HTTP_404_NOT_FOUND)

    @property
    def next_lesson_id(self):
        current = next((row for row in self.rows if row.state == CURRENT), None)
        if current:
            return current.lesson.pk
        done = [row for row in self.rows if row.state == COMPLETED]
        if done:
            return done[-1].lesson.pk
        return self.rows[0].lesson.pk if self.rows else None


def started(enrollment):
    group = enrollment.group
    return group is None or timezone.localdate() >= group.starts_on


def ended(enrollment):
    """Guruh tugadimi (tekin kursda — hech qachon)."""
    group = enrollment.group
    return group is not None and timezone.localdate() > group.ends_on


_UNSET = object()


def recompute(enrollment, modules=None, final=_UNSET):
    """Darslar, bo'lim testlari va yakuniy imtihon holatini hisoblaydi; yangi ochilgan/bajarilganlarni yozadi.

    `modules` / `final` — `course_modules()` / `course_final()` natijasi: guruhdagi ko'p talabani hisoblashda
    (admin API) bir marta olinib, hammasiga beriladi."""
    from . import assessments

    assessments.close_overdue(enrollment)       # vaqti tugagan urinishlar (Celery yo'q — o'qishda yopiladi)
    now = timezone.now()
    snap = Snapshot(enrollment=enrollment, started=started(enrollment), ended=ended(enrollment))
    if enrollment.group_id:
        snap.held = set(LiveSession.objects.filter(group_id=enrollment.group_id, held_at__isnull=False)
                        .values_list("lesson_id", flat=True))
    snap.quiz_passed = set(QuizSubmission.objects.filter(enrollment=enrollment, passed=True)
                           .values_list("lesson_id", flat=True))
    snap.task_sent = set(TaskSubmission.objects.filter(enrollment=enrollment).values_list("lesson_id", flat=True))
    for attempt in ExamAttempt.objects.filter(enrollment=enrollment).order_by("started_at"):
        snap.attempts.setdefault(attempt.exam_id, []).append(attempt)
    for grant in ExamGrant.objects.filter(enrollment=enrollment).only("exam_id", "cycle", "extra"):
        cycles = snap.grants.setdefault(grant.exam_id, {})
        cycles[grant.cycle] = cycles.get(grant.cycle, 0) + grant.extra
    saved = {p.lesson_id: p for p in enrollment.progress.all()}
    dirty = []
    module_open = snap.started
    for module in course_modules(enrollment.course_id) if modules is None else modules:
        previous_done, module_done = True, True
        for lesson in module.lessons.all():
            progress = saved.get(lesson.pk) or LessonProgress(enrollment=enrollment, lesson=lesson)
            changed = False
            done = progress.completed_at is not None or is_done(enrollment, lesson, progress, snap)
            if done and progress.completed_at is None:
                progress.completed_at, changed = now, True
            if done:
                state = COMPLETED
            elif progress.opened_at or (module_open and previous_done):
                state = CURRENT
            else:
                state = LOCKED
            if state != LOCKED and progress.opened_at is None:
                progress.opened_at, changed = now, True
            if changed:
                progress.updated_at = now           # bulk_update auto_now'ni qo'ymaydi
                dirty.append(progress)
            snap.rows.append(Row(lesson=lesson, module=module, progress=progress, state=state, done=done))
            previous_done = done
            module_done = module_done and done
        exam = _exam_state(snap, module, module_open and module_done)
        if exam:
            snap.exams.append(exam)
        module_open = module_open and module_done and (exam is None or exam.passed)
    final = course_final(enrollment.course_id) if final is _UNSET else final
    if final is not None and any(final_parts(final)):
        snap.final = final_state(final, snap.attempts.get(final.pk, []), module_open and bool(snap.rows),
                                 snap.ended, snap.grants.get(final.pk))
    _save(dirty)
    _update_status(snap)
    return snap


def _save(dirty):
    new = [p for p in dirty if p._state.adding]
    old = [p for p in dirty if not p._state.adding]
    if new:
        LessonProgress.objects.bulk_create(new, ignore_conflicts=True)   # parallel so'rov — biri yozadi
    if old:
        LessonProgress.objects.bulk_update(old, ["opened_at", "completed_at", "updated_at"])


def _update_status(snap):
    """active → completed (hammasi bajarildi va testlar o'tildi) yoki suspended (guruh tugadi, o'tolmadi).
    Bir marta completed bo'lgan qaytmaydi."""
    enrollment = snap.enrollment
    finished = (bool(snap.rows) and all(row.done for row in snap.rows) and all(e.passed for e in snap.exams)
                and (snap.final is None or snap.final.passed))
    if enrollment.status == EnrollmentStatus.COMPLETED:
        return
    before = enrollment.status
    if finished:
        enrollment.status, enrollment.completed_at = EnrollmentStatus.COMPLETED, timezone.now()
    elif snap.ended:
        enrollment.status = EnrollmentStatus.SUSPENDED
    else:
        enrollment.status = EnrollmentStatus.ACTIVE
    if enrollment.status != before:
        enrollment.save(update_fields=["status", "completed_at", "updated_at"])


def _open_row(snap, lesson_id):
    row = snap.row(lesson_id)
    if row.state == LOCKED:
        if not snap.started:
            raise _locked("Guruh hali boshlanmagan: darslar boshlanish sanasida ochiladi.")
        raise _locked()
    return row


def _locked_progress(enrollment, lesson):
    """Progress qatorini qulflab oladi (bir talabaning parallel so'rovlari navbatda)."""
    try:
        with transaction.atomic():
            LessonProgress.objects.get_or_create(enrollment=enrollment, lesson=lesson)
    except IntegrityError:
        pass
    return LessonProgress.objects.select_for_update().get(enrollment=enrollment, lesson=lesson)


def save_progress(enrollment, lesson_id, *, watched_seconds=None, pages_viewed=None, slides_viewed=None):
    """Video / PDF / slaydlar progressi. Qiymatlar faqat oshadi."""
    snap = recompute(enrollment)
    row = _open_row(snap, lesson_id)
    lesson, now = row.lesson, timezone.now()
    expected = {LessonType.ZOOM_VIDEO: ("watched_seconds", watched_seconds),
                LessonType.PDF: ("pages_viewed", pages_viewed),
                LessonType.SLIDES: ("slides_viewed", slides_viewed)}.get(lesson.type)
    if expected is None:
        raise _unprocessable("wrong_lesson_type", "Bu dars turida progress yuborilmaydi.")
    name, value = expected
    if value is None:
        raise ApiError("validation_error", "Ma'lumot to'liq emas.", status_code=status.HTTP_400_BAD_REQUEST,
                       fields={name: ["Bu maydon majburiy."]})
    with transaction.atomic():
        progress = _locked_progress(enrollment, lesson)
        if lesson.type == LessonType.ZOOM_VIDEO:
            _add_watched(progress, _material(lesson, "video"), value, now)
        elif lesson.type == LessonType.PDF:
            pdf = _material(lesson, "pdf")
            progress.pages_viewed = max(progress.pages_viewed, min(value, pdf.page_count if pdf else value))
        else:
            progress.slides_viewed = max(progress.slides_viewed, min(value, lesson.slide_total))
        progress.save()
    return recompute(enrollment)


def _add_watched(progress, video, value, now):
    """Spets 5.4: faqat oshadi; o'sish oxirgi so'rovdan beri o'tgan real vaqtdan (+2 s) katta emas;
    uzunlik serverdan (klient yuborgan `duration` ga ishonilmaydi)."""
    if progress.last_progress_at:
        allowed = (now - progress.last_progress_at).total_seconds() + TIME_TOLERANCE
    else:
        allowed = FIRST_PING
    ceiling = video.duration_sec if video else value
    target = min(value, ceiling, progress.watched_seconds + int(allowed))
    progress.watched_seconds = max(progress.watched_seconds, target)
    progress.last_progress_at = now


def complete(enrollment, lesson_id):
    """"O'qib chiqdim" (matn). Jonli dars — mentor "O'tkazildi" bosganda o'zi bajariladi."""
    snap = recompute(enrollment)
    row = _open_row(snap, lesson_id)
    lesson = row.lesson
    if lesson.type == LessonType.ZOOM:
        if row.done:
            return snap
        raise _unprocessable("live_not_held", "Jonli dars hali o'tkazilmagan. Mentor tugatgach ochiladi.")
    if lesson.type != LessonType.TEXT:
        raise _unprocessable("wrong_lesson_type", "Bu dars boshqa yo'l bilan yakunlanadi.")
    with transaction.atomic():
        progress = _locked_progress(enrollment, lesson)
        if progress.read_at is None:
            progress.read_at = timezone.now()
            progress.save(update_fields=["read_at", "updated_at"])
    return recompute(enrollment)


def material_row(enrollment, lesson_id):
    """Material ochiladimi. Jonli dars guruhda hammaga ochiq (progressdan qat'i nazar) —
    Zoom vaqtida orqada qolgan talaba ham kiradi (foydalanuvchi qarori)."""
    snap = recompute(enrollment)
    row = snap.row(lesson_id)
    if row.lesson.type == LessonType.ZOOM and enrollment.group_id:
        return snap, row
    return snap, _open_row(snap, lesson_id)
