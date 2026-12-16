"""Bo'lim testi (modul nazorati): sozlamalar, savollar banki, Excel import, natijalar statistikasi.

Savolda aynan bitta to'g'ri variant, kamida ikkita variant. Talaba javob bergan savol o'chirilmaydi —
nofaol qilinadi (`active=False`, keyingi urinishlarga tushmaydi); javob berilgan variant ham o'chirilmaydi.
"""
import io

from django.db import transaction
from django.db.models import Avg, Count, Q

from apps.siteconfig.services import config as siteconfig

from ..models import Difficulty, Exam, ExamOption, ExamQuestion
from .editor import _full_clean, in_use, invalid, next_order

EXAM_FIELDS = ("title", "question_count", "time_limit_min", "attempts", "pass_score", "shuffle_questions",
               "shuffle_options", "no_return")
LETTERS = "ABCDEF"
DIFFICULTY_NAMES = {"oson": Difficulty.EASY, "o'rta": Difficulty.MEDIUM, "orta": Difficulty.MEDIUM,
                    "o‘rta": Difficulty.MEDIUM, "qiyin": Difficulty.HARD, **{d: d for d in Difficulty.values}}


def save_exam(module, data):
    exam = getattr(module, "exam", None)
    if exam is None:                                     # standart — Sozlamalardan
        config = siteconfig.get()
        exam = Exam(module=module, question_count=config.exam_question_count,
                    time_limit_min=config.exam_time_limit_min, attempts=config.exam_attempts,
                    pass_score=config.exam_pass_score)
    for name in EXAM_FIELDS:
        if name in data:
            setattr(exam, name, data[name])
    _full_clean(exam, exclude=["module"])
    exam.save()
    return exam


def delete_exam(exam):
    from apps.learning.models import ExamAttempt

    attempts = ExamAttempt.objects.filter(exam=exam).count()
    if attempts:
        raise in_use("Talabalar test topshirgan — o'chirib bo'lmaydi.", {"exam_attempts": attempts})
    exam.delete()


# ── savollar ──

def question_usage(exam, question_ids):
    """Javob berilgan yoki ochiq urinishga tushgan savollar."""
    from apps.learning.models import ExamAnswer, ExamAttempt

    ids = {str(pk) for pk in question_ids}
    used = {str(pk) for pk in ExamAnswer.objects.filter(question__in=ids).values_list("question", flat=True)}
    open_attempts = ExamAttempt.objects.filter(exam=exam, submitted_at__isnull=True)
    for row in open_attempts.values_list("question_ids", flat=True):
        used |= ids & {str(pk) for pk in row}
    return used


def _check_options(options, where=""):
    if len(options) < 2:
        raise invalid(where + "kamida ikkita variant kerak.", "options")
    if sum(1 for option in options if option.get("is_correct")) != 1:
        raise invalid(where + "bitta variant to'g'ri deb belgilanishi kerak.", "options")
    if any(not (option.get("text") or "").strip() for option in options):
        raise invalid(where + "variant matni bo'sh.", "options")


def save_question(exam, question, data):
    """Yaratish (`question=None`) yoki yangilash. `options` berilsa — to'liq ro'yxat (`id` bilan)."""
    from apps.learning.models import ExamAnswer

    question = question or ExamQuestion(exam=exam, order=next_order(exam.bank.all()))
    for name in ("text", "difficulty", "active"):
        if name in data:
            setattr(question, name, data[name].strip() if name == "text" else data[name])
    if not (question.text or "").strip():
        raise invalid("Savol matni bo'sh.", "text")
    options = data.get("options")
    if options is None and question._state.adding:
        raise invalid("Variantlarni kiriting.", "options")
    if options is not None:
        _check_options(options)
    _full_clean(question, exclude=["exam"])
    with transaction.atomic():
        question.save()
        if options is not None:
            existing = {str(option.pk): option for option in question.options.all()}
            keep = []
            for order, row in enumerate(options, start=1):
                option = existing.get(str(row.get("id"))) if row.get("id") else None
                if row.get("id") and option is None:
                    raise invalid("Variant topilmadi.", "options")
                option = option or ExamOption(question=question)
                option.order, option.text, option.is_correct = order, row["text"].strip(), bool(row.get("is_correct"))
                option.save()
                keep.append(option.pk)
            removed = question.options.exclude(pk__in=keep)
            chosen = ExamAnswer.objects.filter(option__in=removed).count()
            if chosen:
                raise in_use("Talabalar tanlagan variantni o'chirib bo'lmaydi (matnini o'zgartiring).",
                             {"exam_answers": chosen})
            removed.delete()
    return question


def delete_question(question):
    if question_usage(question.exam_id, [question.pk]):
        raise in_use("Savolga talabalar javob bergan — o'chirib bo'lmaydi, nofaol qiling.",
                     {"answered": True})
    question.delete()


def correct_rates(exam, question_ids=None):
    """Savol bo'yicha to'g'ri javoblar foizi (topshirilgan urinishlardan): {question_id: (pct, javoblar)}."""
    from apps.learning.models import ExamAnswer

    qs = ExamAnswer.objects.filter(attempt__exam=exam, attempt__submitted_at__isnull=False)
    if question_ids is not None:
        qs = qs.filter(question__in=question_ids)
    rows = qs.values("question").annotate(total=Count("pk"), right=Count("pk", filter=Q(option__is_correct=True)))
    return {row["question"]: (round(100 * row["right"] / row["total"]), row["total"]) for row in rows}


def stats(exam, attempts=None):
    """Dizayndagi "Natijalar statistikasi": topshirdi, o'tdi (%), o'rtacha ball, eng ko'p xato qilingan savollar.
    `attempts` — kesilgan urinishlar (masalan, mentor guruhlari bo'yicha)."""
    from apps.learning.models import ExamAnswer, ExamAttempt

    attempts = (attempts if attempts is not None else ExamAttempt.objects.all()).filter(
        exam=exam, submitted_at__isnull=False)
    candidates = attempts.values("enrollment").distinct().count()
    passed = attempts.filter(passed=True).values("enrollment").distinct().count()
    answers = (ExamAnswer.objects.filter(attempt__in=attempts).values("question")
               .annotate(total=Count("pk"), right=Count("pk", filter=Q(option__is_correct=True))))
    hardest = sorted(({"question_id": row["question"], "answers": row["total"],
                       "correct_pct": round(100 * row["right"] / row["total"])} for row in answers if row["total"]),
                     key=lambda row: (row["correct_pct"], -row["answers"]))[:5]
    texts = dict(ExamQuestion.objects.filter(pk__in=[row["question_id"] for row in hardest])
                 .values_list("pk", "text"))
    orders = dict(ExamQuestion.objects.filter(pk__in=[row["question_id"] for row in hardest])
                  .values_list("pk", "order"))
    for row in hardest:
        row["text"], row["order"] = texts.get(row["question_id"], ""), orders.get(row["question_id"])
    return {
        "candidates": candidates,
        "attempts": attempts.count(),
        "passed": passed,
        "pass_rate": round(100 * passed / candidates) if candidates else None,
        "average_score": round(attempts.aggregate(avg=Avg("score"))["avg"] or 0) if candidates else None,
        "hardest": hardest,
    }


# ── Excel ──

HEADERS = ["Savol", "A", "B", "C", "D", "E", "F", "To'g'ri javob (harf)", "Qiyinlik (oson/o'rta/qiyin)"]


def template():
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet.title = "Savollar"
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.append(["Baholashda \"ishonchlilik\" nimani bildiradi?", "Natijalarning barqarorligi",
                  "Topshiriq qiyinligi", "Vaqt chegarasi", "", "", "", "A", "oson"])
    sheet.column_dimensions["A"].width = 60
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _cell(value):
    return "" if value is None else str(value).strip()


def parse_import(content):
    """Excel → savollar ro'yxati. Xato bo'lsa hech narsa saqlanmaydi: `(rows, errors)`."""
    from openpyxl import load_workbook

    try:
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
    except Exception:  # noqa: BLE001 — xlsx emas yoki buzilgan
        raise invalid("Excel fayl o'qilmadi (.xlsx kerak).", "file") from None
    rows, errors = [], []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        values = [_cell(v) for v in (list(values) + [None] * len(HEADERS))[:len(HEADERS)]]
        if not any(values):
            continue
        text, variants, letter, difficulty = values[0], values[1:7], values[7].upper(), values[8].lower()
        options = [{"text": v, "is_correct": LETTERS[i] == letter} for i, v in enumerate(variants) if v]
        problem = None
        if not text:
            problem = "savol matni bo'sh"
        elif len(options) < 2:
            problem = "kamida ikkita variant kerak"
        elif len(letter) != 1 or letter not in LETTERS or not variants[LETTERS.index(letter)]:
            problem = "to'g'ri javob harfi noto'g'ri (A–F, variant bo'sh bo'lmasin)"
        elif difficulty and difficulty not in DIFFICULTY_NAMES:
            problem = "qiyinlik: oson, o'rta yoki qiyin"
        if problem:
            errors.append({"row": number, "message": problem})
            continue
        rows.append({"text": text, "options": options,
                     "difficulty": DIFFICULTY_NAMES.get(difficulty, Difficulty.MEDIUM)})
    if not rows and not errors:
        errors.append({"row": None, "message": "Faylda savol yo'q."})
    return rows, errors


def import_questions(exam, rows):
    with transaction.atomic():
        order = next_order(exam.bank.all())
        for n, row in enumerate(rows):
            question = ExamQuestion.objects.create(exam=exam, text=row["text"], difficulty=row["difficulty"],
                                                   order=order + n)
            ExamOption.objects.bulk_create([
                ExamOption(question=question, order=i, text=option["text"], is_correct=option["is_correct"])
                for i, option in enumerate(row["options"], start=1)
            ])
    return len(rows)
