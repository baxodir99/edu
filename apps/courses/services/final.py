"""Yakuniy imtihon (10b): sozlamalar, namunalar (rasmiy baho + fayllar), namunalar statistikasi.

Test qismining savollar banki — bo'lim testidagi bilan bir xil (`bank.py`: savollar, Excel, statistika),
chunki yakuniy imtihon ham `Exam` (faqat `module` o'rniga `course`). Talaba javob bergan namuna o'chirilmaydi —
nofaol qilinadi; talaba tanlagan daraja ro'yxatdan olib tashlanmaydi.
"""
from django.db import transaction
from django.db.models import Count, Q

from apps.siteconfig.services import config as siteconfig
from apps.uploads.services import files

from ..models import Exam, ExamSample, SampleMedia
from . import bank
from .editor import PART_KIND, _full_clean, in_use, invalid, next_order

FINAL_FIELDS = ("title", "has_test", "has_samples", "question_count", "time_limit_min", "attempts", "pass_score",
                "sample_count", "sample_pass_score", "near_points", "shuffle_questions", "shuffle_options",
                "no_return")
FINAL_TIME_LIMIT = 60          # yangi yakuniy imtihon uchun standart (bo'lim testidan uzunroq)


def final_of(course):
    try:
        return course.final_exam
    except Exam.DoesNotExist:
        return None


def save_final(course, data):
    """Yaratish yoki sozlash. Standart qiymatlar — Sozlamalardagi bo'lim testi qiymatlari."""
    from apps.learning.models import SampleRating

    exam = final_of(course)
    if exam is None:
        config = siteconfig.get()
        exam = Exam(course=course, question_count=config.exam_question_count, attempts=config.exam_attempts,
                    time_limit_min=max(config.exam_time_limit_min, FINAL_TIME_LIMIT),
                    pass_score=config.exam_pass_score, sample_pass_score=config.exam_pass_score)
    for name in FINAL_FIELDS:
        if name in data:
            setattr(exam, name, data[name])
    if "levels" in data:
        exam.levels = ", ".join(level.strip() for level in data["levels"] if level.strip())
    _full_clean(exam, exclude=["module", "course"])
    levels = set(exam.level_list)
    if not exam._state.adding:
        wrong = sorted({s.expert_level for s in exam.samples.all()} - levels)
        if wrong:
            raise invalid(f"Namunalarning rasmiy bahosi darajalarda yo'q: {', '.join(wrong)}.", "levels")
        used = set(SampleRating.objects.filter(attempt__exam=exam).values_list("level", flat=True))
        if used - levels:
            raise in_use("Talabalar tanlagan darajani ro'yxatdan olib bo'lmaydi.", {"levels": sorted(used - levels)})
    exam.save()
    return exam


def delete_final(exam):
    bank.delete_exam(exam)          # urinish bo'lsa 409


# ── namunalar ──

def sample_usage(exam, sample_ids):
    """Baholangan yoki ochiq urinishga tushgan namunalar."""
    from apps.learning.models import ExamAttempt, SampleRating

    ids = {str(pk) for pk in sample_ids}
    used = {str(pk) for pk in SampleRating.objects.filter(sample__in=ids).values_list("sample", flat=True)}
    for row in ExamAttempt.objects.filter(exam=exam, submitted_at__isnull=True).values_list("sample_ids", flat=True):
        used |= ids & {str(pk) for pk in row}
    return used


def save_sample(exam, sample, data):
    """Yaratish (`sample=None`) yoki yangilash. `media` berilsa — to'liq ro'yxat (`id` yoki `mediaId`)."""
    sample = sample or ExamSample(exam=exam, order=next_order(exam.samples.all()))
    for name in ("title", "instruction", "expert_level", "active"):
        if name in data:
            setattr(sample, name, data[name].strip() if name in ("title", "expert_level") else data[name])
    if not (sample.title or "").strip():
        raise invalid("Namuna nomi bo'sh.", "title")
    levels = exam.level_list
    if sample.expert_level not in levels:
        raise invalid(f"Rasmiy baho darajalardan biri bo'lsin ({', '.join(levels)}).", "expert_level")
    media = data.get("media")
    if media is None and sample._state.adding:
        raise invalid("Namuna faylini yuklang.", "media")
    _full_clean(sample, exclude=["exam"])
    with transaction.atomic():
        sample.save()
        if media is not None:
            _save_media(sample, media)
    return sample


def _save_media(sample, rows):
    if not rows:
        raise invalid("Kamida bitta fayl kerak.", "media")
    existing = {str(item.pk): item for item in sample.media.all()}
    keep = []
    for order, row in enumerate(rows, start=1):
        item = existing.get(str(row.get("id"))) if row.get("id") else None
        if row.get("id") and item is None:
            raise invalid(f"{order}-fayl topilmadi.", "media")
        item = item or SampleMedia(sample=sample)
        if row.get("media_id"):
            upload = files.resolve(row["media_id"], list(PART_KIND), "media")
            files.attach(upload, item, "file")
            item.kind = PART_KIND[upload.kind]
        if not item.file:
            raise invalid(f"{order}-fayl: faylni yuklang.", "media")
        item.order = order
        item.save()
        keep.append(item.pk)
    sample.media.exclude(pk__in=keep).delete()


def delete_sample(sample):
    if sample_usage(sample.exam, [sample.pk]):
        raise in_use("Namunani talabalar baholagan — o'chirib bo'lmaydi, nofaol qiling.", {"rated": True})
    sample.delete()


def sample_stats(exam, attempts=None):
    """Namuna bo'yicha: baholar soni, aniq mos va bir pog'ona farq foizi (topshirilgan urinishlardan)."""
    from apps.learning.models import ExamAttempt, SampleRating

    attempts = (attempts if attempts is not None else ExamAttempt.objects.all()).filter(
        exam=exam, submitted_at__isnull=False)
    levels = exam.level_list
    rows = {}
    for sample_id, level, expert in (SampleRating.objects.filter(attempt__in=attempts)
                                     .values_list("sample", "level", "sample__expert_level")):
        row = rows.setdefault(sample_id, {"ratings": 0, "exact": 0, "near": 0})
        row["ratings"] += 1
        diff = distance(level, expert, levels)
        row["exact"] += diff == 0
        row["near"] += diff == 1
    return {pk: {"ratings": row["ratings"], "exact_pct": round(100 * row["exact"] / row["ratings"]),
                 "near_pct": round(100 * row["near"] / row["ratings"])} for pk, row in rows.items()}


def distance(level, expert, levels):
    """Pog'onalar farqi (None — daraja ro'yxatda yo'q)."""
    if level in levels and expert in levels:
        return abs(levels.index(level) - levels.index(expert))
    return None


def issues(course):
    """Kurs nashr tekshiruviga (`editor.issues`): yakuniy imtihon to'liq emasligi — ogohlantirish."""
    exam = final_of(course)
    if exam is None:
        return []
    found = []
    counts = Exam.objects.filter(pk=exam.pk).aggregate(
        questions=Count("bank", filter=Q(bank__active=True), distinct=True),
        samples=Count("samples", filter=Q(samples__active=True), distinct=True))
    if exam.has_test and counts["questions"] < exam.question_count:
        found.append({"level": "warning", "code": "final_small_bank",
                      "message": f"Yakuniy imtihonda faol savollar {counts['questions']} ta, urinishga "
                                 f"{exam.question_count} ta kerak.", "exam_id": exam.pk})
    if exam.has_samples and not counts["samples"]:
        found.append({"level": "warning", "code": "final_no_samples",
                      "message": "Yakuniy imtihonda faol namuna yo'q.", "exam_id": exam.pk})
    return found

