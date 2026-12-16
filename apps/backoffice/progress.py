"""Talabalar o'qishini admin uchun hisoblash: holat talaba API'sidagi bilan BIR XIL manbadan
(`learning.services.progress.recompute`). Kurs tuzilmasi bir marta olinib, hammaga beriladi.

Eslatma: har talabaga ~6 so'rov (urinishlar, javoblar, progress). 200 kishilik guruhda sezilarli —
kerak bo'lsa 11-bosqichda kesh (spets: 60 soniya) qo'shiladi.
"""
from apps.learning.services.progress import COMPLETED, course_final, course_modules, recompute


def snapshots(enrollments):
    """{enrollment.pk: Snapshot}"""
    structure, result = {}, {}
    for enrollment in enrollments:
        if enrollment.course_id not in structure:
            structure[enrollment.course_id] = (course_modules(enrollment.course_id),
                                               course_final(enrollment.course_id))
        modules, final = structure[enrollment.course_id]
        result[enrollment.pk] = recompute(enrollment, modules, final)
    return result


def summary(snap):
    rows = snap.rows
    done = sum(1 for row in rows if row.state == COMPLETED)
    current = next((row for row in rows if row.state != COMPLETED), None)
    exam = next((state for state in snap.exams if not state.passed), None)       # joriy bo'lim testi
    return {
        "last_activity_at": snap.enrollment.last_activity_at,
        "current_exam": exam and {**exam_body(exam), "module_order": _module_order(snap, exam.module_id)},
        "progress": round(100 * done / len(rows)) if rows else 0,
        "lessons_done": done, "lessons_total": len(rows),
        "exams_passed": sum(1 for exam in snap.exams if exam.passed), "exams_total": len(snap.exams),
        "final_exam": snap.final and exam_body(snap.final),
        "current_lesson": current and {"id": current.lesson.pk, "title": current.lesson.title,
                                       "module_order": current.module.order, "state": current.state},
    }


def _module_order(snap, module_id):
    return next((row.module.order for row in snap.rows if row.module.pk == module_id), None)


def exam_body(state):
    return {
        "exam_id": state.exam.pk, "module_id": state.module_id, "status": state.status,
        "attempts_used": state.attempts_used, "attempts_allowed": state.attempts_allowed,
        "attempts_left": state.attempts_left, "extra": state.extra, "cycle": state.cycle,
        "best_score": state.best_score, "in_progress": state.open_attempt is not None,
    }


def roadmap(snap):
    """Bo'lim → darslar (holat bilan) → bo'lim testi."""
    modules, by_id = [], {}
    for row in snap.rows:
        module = by_id.get(row.module.pk)
        if module is None:
            module = by_id[row.module.pk] = {"id": row.module.pk, "order": row.module.order,
                                             "title": row.module.title, "lessons": [], "exam": None}
            modules.append(module)
        module["lessons"].append({
            "id": row.lesson.pk, "title": row.lesson.title, "type": row.lesson.type, "state": row.state,
            "opened_at": row.progress.opened_at, "completed_at": row.progress.completed_at,
            "watched_seconds": row.progress.watched_seconds,
        })
    for state in snap.exams:
        if state.module_id in by_id:
            by_id[state.module_id]["exam"] = exam_body(state)
    return modules
