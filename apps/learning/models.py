"""Talabaning kursdagi o'qishi va guruhdagi jonli darslar. Progress va testlar — 7-bosqichda."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class EnrollmentStatus(models.TextChoices):
    ACTIVE = "active", "O'qimoqda"
    COMPLETED = "completed", "Tugatdi"
    SUSPENDED = "suspended", "O'tolmadi"


class CertificateDecision(models.TextChoices):
    ISSUED = "issued", "Beriladi"
    DENIED = "denied", "Berilmaydi"


class Enrollment(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="talaba", on_delete=models.PROTECT, related_name="enrollments"
    )
    course = models.ForeignKey(
        "courses.Course", verbose_name="kurs", on_delete=models.PROTECT, related_name="enrollments"
    )
    group = models.ForeignKey(
        "admissions.CourseGroup", verbose_name="guruh", on_delete=models.PROTECT,
        null=True, blank=True, related_name="enrollments", help_text="Tekin kursda bo'sh.",
    )
    status = models.CharField("holati", max_length=10, choices=EnrollmentStatus.choices,
                              default=EnrollmentStatus.ACTIVE)
    completed_at = models.DateTimeField("tugatgan", null=True, blank=True)
    last_activity_at = models.DateTimeField(
        "oxirgi faollik", null=True, blank=True, editable=False,
        help_text="Talaba kurs bilan oxirgi marta ishlagan vaqt (≈5 daq aniqlikda).")
    # Sertifikat qarori (10a) — admin belgilaydi; `status` (o'qish holati) undan alohida, avtomatik.
    certificate_decision = models.CharField("sertifikat qarori", max_length=10, blank=True,
                                            choices=CertificateDecision.choices, editable=False)
    decided_at = models.DateTimeField("qaror vaqti", null=True, blank=True, editable=False)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="qaror qildi", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+", editable=False)
    decision_note = models.CharField("qaror izohi", max_length=255, blank=True, editable=False)

    class Meta:
        verbose_name = "o'qish"
        verbose_name_plural = "o'qishlar"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["user", "course"], condition=Q(group__isnull=True),
                                    name="one_open_enrollment_per_course"),
            models.UniqueConstraint(fields=["user", "group"], condition=Q(group__isnull=False),
                                    name="one_enrollment_per_group"),
        ]

    def __str__(self):
        return f"{self.user} — {self.course}"


class ActivityDay(models.Model):
    """Talaba shu kuni kurs bilan ishladi (dars, test, topshiriq...) — bosh sahifadagi haftalik faollik
    uchun. Kuniga bitta qator (`learning.services.activity.touch`)."""

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="activity_days")
    day = models.DateField("kun", db_index=True)

    class Meta:
        verbose_name = "faol kun"
        verbose_name_plural = "faol kunlar"
        constraints = [models.UniqueConstraint(fields=["enrollment", "day"], name="one_activity_per_day")]


class LiveSession(BaseModel):
    """Guruhda jonli (Zoom) darsning o'tkazilishi: har jonli dars uchun bitta.

    Admin yoki mentor vaqt va havolani qo'yadi (odatda o'sha kuni), dars tugagach
    "O'tkazildi" bosadi. Shundan keyin guruhdagi hamma uchun bu dars o'tilgan
    hisoblanadi — qatnashgan-qatnashmaganidan qat'i nazar (foydalanuvchi qarori,
    2026-12-14). Yozuv ixtiyoriy, ko'rish majburiy emas.
    Qatorlar avtomatik yaratiladi (`signals.py`): guruh yoki jonli dars qo'shilganda.
    """

    group = models.ForeignKey(
        "admissions.CourseGroup", verbose_name="guruh", on_delete=models.CASCADE, related_name="live_sessions"
    )
    lesson = models.ForeignKey(
        "courses.Lesson", verbose_name="jonli dars", on_delete=models.CASCADE, related_name="live_sessions",
        limit_choices_to={"type": "zoom"},
    )
    starts_at = models.DateTimeField("boshlanadi", null=True, blank=True)
    join_url = models.URLField("Zoom havolasi", max_length=500, blank=True,
                               help_text="Darsdan oldin qo'yiladi. Talabalarga dars o'tkazilguncha ko'rinadi.")
    recording_url = models.URLField("yozuv havolasi", max_length=500, blank=True,
                                    help_text="Ixtiyoriy. Ko'rish majburiy emas.")
    held_at = models.DateTimeField("o'tkazildi", null=True, blank=True, editable=False)
    held_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="belgiladi", on_delete=models.SET_NULL,
        null=True, blank=True, editable=False, related_name="+",
    )
    reminded_at = models.DateTimeField("eslatma yuborildi", null=True, blank=True, editable=False,
                                       help_text="Talabalarga eslatma (10c). Vaqt o'zgarsa qayta yuboriladi.")

    class Meta:
        verbose_name = "jonli dars (guruhda)"
        verbose_name_plural = "jonli darslar"
        ordering = ("lesson__module__order", "lesson__order")
        constraints = [models.UniqueConstraint(fields=["group", "lesson"], name="one_session_per_live_lesson")]

    def __str__(self):
        return f"{self.lesson.module.order}-bo'lim · {self.lesson.title}"

    @property
    def is_held(self):
        return self.held_at is not None

    def save(self, *args, **kwargs):
        """Vaqt o'zgarsa (ko'chirilsa) eslatma yangi vaqtga qayta yuboriladi."""
        if self.reminded_at and not self._state.adding:
            old = LiveSession.objects.filter(pk=self.pk).values_list("starts_at", flat=True).first()
            if old != self.starts_at:
                self.reminded_at = None
                if kwargs.get("update_fields") is not None:
                    kwargs["update_fields"] = {*kwargs["update_fields"], "reminded_at"}
        super().save(*args, **kwargs)


class Attendance(BaseModel):
    """Jonli darsda kim qatnashgani — mentor yoki admin belgilaydi (Zoom API yo'q).

    Faqat yoziladi: zanjirni TO'SMAYDI — dars "O'tkazildi" bo'lsa hamma uchun o'tilgan
    (foydalanuvchi qarori, 2026-12-14). Guruh progressida va talaba sahifasida ko'rinadi.
    """

    session = models.ForeignKey(LiveSession, verbose_name="jonli dars", on_delete=models.CASCADE,
                                related_name="attendance")
    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="attendance")
    attended = models.BooleanField("qatnashdi", default=False)
    minutes = models.PositiveSmallIntegerField("necha daqiqa", null=True, blank=True)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="belgiladi", on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "qatnashuv"
        verbose_name_plural = "qatnashuv"
        constraints = [models.UniqueConstraint(fields=["session", "enrollment"], name="one_mark_per_session")]

    def __str__(self):
        return f"{self.enrollment.user} — {'qatnashdi' if self.attended else 'qatnashmadi'}"


class LessonProgress(BaseModel):
    """Talabaning bitta darsdagi izi. Holat (locked/current/completed) saqlanmaydi —
    har so'rovda `services/progress.recompute()` hisoblaydi.

    `opened_at` — dars bir marta ochilgan bo'lsa, kurs o'zgarsa ham qayta yopilmaydi.
    `completed_at` — bir marta bajarilgan dars bajarilgan bo'lib qoladi (bo'lim testi
    qayta ko'rish siklida 7b nollaydi).
    """

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="progress")
    lesson = models.ForeignKey("courses.Lesson", verbose_name="dars", on_delete=models.CASCADE, related_name="+")
    opened_at = models.DateTimeField("ochilgan", null=True, blank=True)
    completed_at = models.DateTimeField("bajarilgan", null=True, blank=True)
    watched_seconds = models.PositiveIntegerField("ko'rilgan (soniya)", default=0)
    last_progress_at = models.DateTimeField("oxirgi video so'rovi", null=True, blank=True)
    pages_viewed = models.PositiveIntegerField("ko'rilgan sahifalar", default=0)
    slides_viewed = models.PositiveIntegerField("ko'rilgan slaydlar", default=0)
    read_at = models.DateTimeField("\"O'qib chiqdim\"", null=True, blank=True)

    class Meta:
        verbose_name = "dars progressi"
        verbose_name_plural = "darslar progressi"
        constraints = [models.UniqueConstraint(fields=["enrollment", "lesson"], name="one_progress_per_lesson")]

    def __str__(self):
        return f"{self.lesson.module.order}-bo'lim · {self.lesson.title}"


class QuizSubmission(BaseModel):
    """Kichik test (QUIZ) javobi. Har topshirish — yangi qator (tarix). Dars bajarilgan =
    kamida bittasi `passed`."""

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="quiz_submissions")
    lesson = models.ForeignKey("courses.Lesson", verbose_name="dars", on_delete=models.CASCADE, related_name="+")
    answers = models.JSONField("javoblar", default=dict)
    correct = models.PositiveIntegerField("to'g'ri")
    total = models.PositiveIntegerField("jami")
    score = models.PositiveIntegerField("ball (%)")
    passed = models.BooleanField("o'tdi")
    wrong_question_ids = models.JSONField("xato savollar", default=list)

    class Meta:
        verbose_name = "kichik test javobi"
        verbose_name_plural = "kichik test javoblari"
        ordering = ("-created_at",)


class TaskStatus(models.TextChoices):
    SUBMITTED = "submitted", "Yuborildi"
    ACCEPTED = "accepted", "Qabul qilindi"
    RETURNED = "returned", "Qaytarildi"


class TaskSubmission(BaseModel):
    """Topshiriq (TASK) javobi: har qismga daraja (+ izoh). Bitta dars — bitta qator;
    mentor qaytarsa talaba qayta yuboradi (qator yangilanadi). Zanjir mentorni kutmaydi."""

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="task_submissions")
    lesson = models.ForeignKey("courses.Lesson", verbose_name="dars", on_delete=models.CASCADE, related_name="+")
    status = models.CharField("holati", max_length=10, choices=TaskStatus.choices, default=TaskStatus.SUBMITTED)
    text = models.TextField("izoh / asoslash", blank=True)
    submitted_at = models.DateTimeField("yuborilgan")
    mentor_comment = models.TextField("mentor izohi", blank=True, help_text="Talabaga ko'rsatiladi.")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="tekshirdi", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField("tekshirilgan", null=True, blank=True)

    class Meta:
        verbose_name = "topshiriq javobi"
        verbose_name_plural = "topshiriq javoblari"
        ordering = ("-submitted_at",)
        constraints = [models.UniqueConstraint(fields=["enrollment", "lesson"], name="one_task_submission")]

    def __str__(self):
        return f"{self.enrollment.user} — {self.lesson.title}"


class TaskAnswer(models.Model):
    submission = models.ForeignKey(TaskSubmission, verbose_name="javob", on_delete=models.CASCADE,
                                   related_name="answers")
    part = models.ForeignKey("courses.AssignmentPart", verbose_name="qism", on_delete=models.CASCADE, related_name="+")
    level = models.CharField("daraja", max_length=10)
    comment = models.TextField("izoh", blank=True)

    class Meta:
        verbose_name = "qism javobi"
        verbose_name_plural = "qismlar javoblari"
        constraints = [models.UniqueConstraint(fields=["submission", "part"], name="one_answer_per_part")]

    def __str__(self):
        return self.part.title


class ExamAttempt(BaseModel):
    """Bo'lim testi urinishi. Savollar bankdan tasodifiy tanlanib shu yerda saqlanadi.

    `cycle` — qayta ko'rish sikli: siklda `exam.attempts` ta urinish; tugasa bo'lim
    materiallari qayta ko'riladi va keyingi sikl boshlanadi (foydalanuvchi qarori).
    Urinish topshirilganda sarflanadi, boshlanganda emas.
    """

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="exam_attempts")
    exam = models.ForeignKey("courses.Exam", verbose_name="bo'lim testi", on_delete=models.CASCADE, related_name="+")
    cycle = models.PositiveIntegerField("sikl", default=1)
    question_ids = models.JSONField("savollar", default=list)
    option_order = models.JSONField("variantlar tartibi", default=dict)
    started_at = models.DateTimeField("boshlangan")
    deadline = models.DateTimeField("muddat")
    submitted_at = models.DateTimeField("topshirilgan", null=True, blank=True)
    auto_submitted = models.BooleanField("vaqt tugab yopildi", default=False)
    correct = models.PositiveIntegerField("to'g'ri", null=True, blank=True)
    total = models.PositiveIntegerField("jami", null=True, blank=True)
    score = models.PositiveIntegerField("ball (%)", null=True, blank=True)
    passed = models.BooleanField("o'tdi", default=False)
    # yakuniy imtihonning namunalar qismi (10b); bo'lim testida bo'sh
    sample_ids = models.JSONField("namunalar", default=list, blank=True)
    sample_points = models.DecimalField("namunalar balli", max_digits=7, decimal_places=2, null=True, blank=True)
    sample_total = models.PositiveIntegerField("namunalar soni", null=True, blank=True)
    sample_score = models.PositiveIntegerField("namunalar balli (%)", null=True, blank=True)

    class Meta:
        verbose_name = "test urinishi"
        verbose_name_plural = "test urinishlari"
        ordering = ("-started_at",)
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "exam"], condition=Q(submitted_at__isnull=True),
                                    name="one_open_attempt"),
        ]

    def __str__(self):
        return f"{self.enrollment.user} — {self.exam} ({self.cycle}-sikl)"


class ExamGrant(BaseModel):
    """Admin bergan qo'shimcha urinish (dizayn: "Qo'shimcha urinish berish").

    Shu siklda ruxsat etilgan urinishlar `exam.attempts + extra`. Sikl tugamasidan (bo'lim materiallari
    nollanmasidan) oldin beriladi; guruh tugagan bo'lsa ham test qayta ochiladi.
    """

    enrollment = models.ForeignKey(Enrollment, verbose_name="o'qish", on_delete=models.CASCADE,
                                   related_name="exam_grants")
    exam = models.ForeignKey("courses.Exam", verbose_name="bo'lim testi", on_delete=models.CASCADE, related_name="+")
    cycle = models.PositiveIntegerField("sikl")
    extra = models.PositiveSmallIntegerField("qo'shimcha urinish", default=1)
    reason = models.CharField("sabab", max_length=255, blank=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="bergan", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "qo'shimcha urinish"
        verbose_name_plural = "qo'shimcha urinishlar"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.enrollment.user} — {self.exam} (+{self.extra})"


class ExamAnswer(models.Model):
    attempt = models.ForeignKey(ExamAttempt, verbose_name="urinish", on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey("courses.ExamQuestion", verbose_name="savol", on_delete=models.CASCADE,
                                 related_name="+")
    option = models.ForeignKey("courses.ExamOption", verbose_name="javob", on_delete=models.CASCADE, related_name="+")
    answered_at = models.DateTimeField("javob vaqti", auto_now=True)

    class Meta:
        verbose_name = "test javobi"
        verbose_name_plural = "test javoblari"
        constraints = [models.UniqueConstraint(fields=["attempt", "question"], name="one_answer_per_question")]

    def __str__(self):
        return self.question.text[:60]


class SampleRating(models.Model):
    """Yakuniy imtihonda namunaga talaba qo'ygan daraja."""

    attempt = models.ForeignKey(ExamAttempt, verbose_name="urinish", on_delete=models.CASCADE, related_name="ratings")
    sample = models.ForeignKey("courses.ExamSample", verbose_name="namuna", on_delete=models.CASCADE,
                               related_name="+")
    level = models.CharField("daraja", max_length=10)
    answered_at = models.DateTimeField("javob vaqti", auto_now=True)

    class Meta:
        verbose_name = "namuna bahosi"
        verbose_name_plural = "namunalar baholari"
        constraints = [models.UniqueConstraint(fields=["attempt", "sample"], name="one_rating_per_sample")]

    def __str__(self):
        return f"{self.sample} — {self.level}"
