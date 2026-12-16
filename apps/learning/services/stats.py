"""Profil statistikasi (`newD`: `ProfileStats` — Profil va bosh sahifa).

- `courses_completed` — o'qishi `completed` bo'lgan kurslar (hamma darslar + testlar + yakuniy imtihon);
- `hours_learned` — bajarilgan darslarning davomiyligi (`Lesson.duration_min`) yig'indisi, soat (0.1 aniqlikda);
- `streak_days` — ketma-ket faol kunlar (`ActivityDay`): bugun hali kirmagan bo'lsa ham kechagacha seriya saqlanadi.
"""
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from ..models import ActivityDay, Enrollment, EnrollmentStatus, LessonProgress

STREAK_WINDOW = 400         # kun: shundan uzoq seriya hisoblanmaydi (so'rov cheklangan)


def profile_stats(user, today=None):
    today = today or timezone.localdate()
    completed = (Enrollment.objects.filter(user=user, status=EnrollmentStatus.COMPLETED)
                 .values("course").distinct().count())
    minutes = (LessonProgress.objects.filter(enrollment__user=user, completed_at__isnull=False)
               .aggregate(total=Sum("lesson__duration_min"))["total"] or 0)
    days = set(ActivityDay.objects.filter(enrollment__user=user, day__gt=today - timedelta(days=STREAK_WINDOW))
               .values_list("day", flat=True))
    day, streak = (today if today in days else today - timedelta(days=1)), 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return {"courses_completed": completed, "hours_learned": round(minutes / 60, 1), "streak_days": streak,
            "active_today": today in days}
