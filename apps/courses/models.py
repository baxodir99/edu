"""Kurs kontenti: kurs → bo'limlar → darslar (6 tur) va bo'lim testi.

Kurs — bir marta tuziladigan dastur. Uning oqimlari (guruh: sanalar, o'rinlar,
narx, jonli dars vaqti) 3-bosqichda alohida modelda bo'ladi.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models

from apps.common.models import BaseModel

VIDEO_EXTENSIONS = ["mp4", "webm"]
AUDIO_EXTENSIONS = ["mp3", "m4a", "ogg", "wav", "webm"]
IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]


def lines(text):
    """Admin matn maydonidagi qatorlar (bo'shlari tashlanadi)."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def paragraphs(text):
    """Bo'sh qator bilan ajratilgan xatboshilar."""
    blocks = (text or "").replace("\r\n", "\n").split("\n\n")
    return [" ".join(block.split()) for block in blocks if block.strip()]


class Ordered(BaseModel):
    order = models.PositiveIntegerField("tartib", default=0)

    class Meta:
        abstract = True
        ordering = ("order", "created_at")


class Mentor(BaseModel):
    """Kurs muallifi / o'qituvchi. Platformada akkaunti bo'lmasligi ham mumkin."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="akkaunt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mentor_profile",
        limit_choices_to={"role": "mentor"},
        help_text="Mentor platformada ishlasa (muhokama, uy vazifasi) — uning akkaunti.",
    )
    name = models.CharField("F.I.Sh.", max_length=255)
    position = models.CharField("lavozimi", max_length=255, blank=True)
    bio = models.TextField("ma'lumot", blank=True)
    photo = models.ImageField(
        "rasm",
        upload_to="mentors/",
        blank=True,
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS)],
    )

    class Meta:
        verbose_name = "mentor"
        verbose_name_plural = "mentorlar"
        ordering = ("name",)

    def __str__(self):
        return self.name


class CourseAccess(models.TextChoices):
    GROUP = "group", "Pullik — guruh, ariza va to'lov bilan"
    OPEN = "open", "Tekin — ochiq, o'zi yoziladi"


class Course(BaseModel):
    title = models.CharField("nomi", max_length=255)
    category = models.CharField(
        "yo'nalish", max_length=100, help_text="Katalog filtri, masalan: Gapirish, Yozish."
    )
    access = models.CharField(
        "turi", max_length=10, choices=CourseAccess.choices, default=CourseAccess.GROUP
    )
    level = models.CharField("darajasi", max_length=100, default="Malaka oshirish")
    mentor = models.ForeignKey(
        Mentor, verbose_name="mentor", on_delete=models.PROTECT, related_name="courses"
    )
    hours = models.PositiveIntegerField("hajmi (soat)", default=0)
    cover = models.ImageField(
        "muqova",
        upload_to="courses/covers/",
        blank=True,
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS)],
    )
    intro_video = models.FileField(
        "tanishtiruv videosi",
        upload_to="courses/intro/",
        blank=True,
        validators=[FileExtensionValidator(VIDEO_EXTENSIONS)],
    )
    intro_video_url = models.URLField(
        "tanishtiruv videosi (havola)", blank=True, help_text="Fayl yuklanmasa — tashqi havola."
    )
    summary = models.CharField("qisqa tavsif", max_length=300, help_text="Katalog kartasida.")
    description = models.TextField(
        "to'liq tavsif", blank=True, help_text="Xatboshilar orasida bitta bo'sh qator."
    )
    outcomes = models.TextField("natijalar", blank=True, help_text="Har biri yangi qatorda.")
    topics = models.TextField("mavzular (teglar)", blank=True, help_text="Har biri yangi qatorda.")
    is_published = models.BooleanField(
        "saytda ko'rinadi", default=False, help_text="Belgilanmasa — faqat admin panelda."
    )
    order = models.PositiveIntegerField("tartib", default=0)

    class Meta:
        verbose_name = "kurs"
        verbose_name_plural = "kurslar"
        ordering = ("order", "-created_at")

    def __str__(self):
        return self.title

    @property
    def certificate(self):
        """Sertifikat faqat pullik (guruh) kursda — tekin kursda yakuniy imtihon yo'q."""
        return self.access == CourseAccess.GROUP


class RequirementKind(models.TextChoices):
    KNOWLEDGE = "knowledge", "Bilim / tajriba"
    EQUIPMENT = "equipment", "Jihoz"


class Requirement(Ordered):
    course = models.ForeignKey(Course, verbose_name="kurs", on_delete=models.CASCADE, related_name="requirements")
    text = models.CharField("talab", max_length=300)
    kind = models.CharField(
        "turi", max_length=10, choices=RequirementKind.choices, default=RequirementKind.KNOWLEDGE
    )

    class Meta(Ordered.Meta):
        verbose_name = "talab"
        verbose_name_plural = "talablar"

    def __str__(self):
        return self.text


class Module(Ordered):
    course = models.ForeignKey(Course, verbose_name="kurs", on_delete=models.CASCADE, related_name="modules")
    title = models.CharField("nomi", max_length=255)
    duration_label = models.CharField(
        "hajmi (matn)",
        max_length=50,
        blank=True,
        help_text="Masalan: \"2 soat\". Bo'sh bo'lsa darslar davomiyligidan hisoblanadi.",
    )

    class Meta(Ordered.Meta):
        verbose_name = "bo'lim"
        verbose_name_plural = "bo'limlar"

    def __str__(self):
        return f"{self.course} — {self.title}"


class LessonKind(models.TextChoices):
    VIDEO = "video", "Video dars"
    READING = "reading", "O'qish materiali"
    RATING = "rating", "Amaliy baholash"
    DISCUSSION = "discussion", "Muhokama"
    HOMEWORK = "homework", "Uyga vazifa"
    LIVE = "live", "Jonli mashg'ulot"


DEFAULT_LEVELS = "A2, B1, B2, C1"


class Lesson(Ordered):
    """Bo'limdagi bitta qadam. Turiga qarab qaysi maydonlar kerakligi `clean()` da."""

    module = models.ForeignKey(Module, verbose_name="bo'lim", on_delete=models.CASCADE, related_name="lessons")
    kind = models.CharField("turi", max_length=12, choices=LessonKind.choices)
    title = models.CharField("nomi", max_length=255)
    duration = models.PositiveIntegerField(
        "davomiyligi (soniya)",
        default=0,
        help_text="Video uchun — video uzunligi (95% shu bo'yicha); boshqalar uchun — taxminiy ish vaqti.",
    )
    # video
    video = models.FileField(
        "video fayl",
        upload_to="lessons/videos/",
        blank=True,
        validators=[FileExtensionValidator(VIDEO_EXTENSIONS)],
    )
    video_url = models.URLField("video havola", blank=True, help_text="Fayl yuklanmasa.")
    # discussion
    prompt = models.TextField("muhokama savoli", blank=True)
    # rating
    levels = models.CharField(
        "baholash darajalari",
        max_length=100,
        blank=True,
        default=DEFAULT_LEVELS,
        help_text="Vergul bilan, pastdan yuqoriga.",
    )
    # live
    live_minutes = models.PositiveIntegerField(
        "jonli dars (daqiqa)", default=90, help_text="Vaqti va havolasi guruhda belgilanadi."
    )
    platform = models.CharField("platforma", max_length=50, blank=True, default="Zoom")

    class Meta(Ordered.Meta):
        verbose_name = "dars"
        verbose_name_plural = "darslar"

    def __str__(self):
        return f"{self.get_kind_display()}: {self.title}"

    @property
    def level_list(self):
        return [level.strip() for level in self.levels.split(",") if level.strip()]

    def clean(self):
        errors = {}
        if self.kind == LessonKind.VIDEO:
            if not self.video and not self.video_url:
                errors["video"] = "Video dars uchun fayl yoki havola kerak."
            if not self.duration:
                errors["duration"] = "Video uzunligini kiriting — 95% shart shundan hisoblanadi."
        if self.kind == LessonKind.DISCUSSION and not self.prompt.strip():
            errors["prompt"] = "Muhokama uchun savol kerak."
        if self.kind == LessonKind.RATING and len(self.level_list) < 2:
            errors["levels"] = "Kamida ikkita daraja kerak (masalan: A2, B1, B2, C1)."
        if errors:
            raise ValidationError(errors)


class BlockKind(models.TextChoices):
    PARAGRAPH = "paragraph", "Xatboshi"
    CALLOUT = "callout", "Ajratilgan izoh"


class TranscriptBlock(Ordered):
    """Dars ostidagi matn: konspekt, o'qish materiali, topshiriq sharti."""

    lesson = models.ForeignKey(Lesson, verbose_name="dars", on_delete=models.CASCADE, related_name="blocks")
    kind = models.CharField(
        "turi", max_length=10, choices=BlockKind.choices, default=BlockKind.PARAGRAPH
    )
    title = models.CharField("sarlavha", max_length=255, blank=True, help_text="Faqat izoh uchun.")
    text = models.TextField("matn")

    class Meta(Ordered.Meta):
        verbose_name = "matn bloki"
        verbose_name_plural = "matn bloklari"

    def __str__(self):
        return self.title or self.text[:60]


class RatingSample(Ordered):
    """Baholash mashqi yoki uy vazifasidagi yozuv (nomzod javobi)."""

    lesson = models.ForeignKey(Lesson, verbose_name="dars", on_delete=models.CASCADE, related_name="samples")
    title = models.CharField("nomi", max_length=255)
    prompt = models.TextField("topshiriq kartasi", blank=True)
    audio = models.FileField(
        "audio",
        upload_to="lessons/samples/",
        blank=True,
        validators=[FileExtensionValidator(AUDIO_EXTENSIONS)],
    )
    audio_url = models.URLField("audio havola", blank=True)
    expert_level = models.CharField(
        "ekspert bahosi",
        max_length=10,
        blank=True,
        help_text="Nomzod baholab bo'lgach ko'rsatiladi; oldin hech qachon yuborilmaydi.",
    )

    class Meta(Ordered.Meta):
        verbose_name = "namuna"
        verbose_name_plural = "namunalar"

    def __str__(self):
        return self.title


class Quiz(BaseModel):
    """Bo'lim testi. Sozlamalari (vaqt, chegara, urinishlar) shu yerda — admin boshqaradi."""

    module = models.OneToOneField(
        Module, verbose_name="bo'lim", on_delete=models.CASCADE, related_name="quiz"
    )
    title = models.CharField("nomi", max_length=255, blank=True, help_text="Bo'sh bo'lsa bo'lim nomi.")
    time_limit = models.PositiveIntegerField("vaqt (daqiqa)", default=35, validators=[MinValueValidator(1)])
    pass_score = models.PositiveIntegerField(
        "o'tish chegarasi (%)", default=75, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    attempts_allowed = models.PositiveIntegerField(
        "urinishlar soni",
        default=3,
        validators=[MinValueValidator(1)],
        help_text="Shundan keyin ham o'tolmasa — nomzod kursdan qoladi.",
    )
    question_count = models.PositiveIntegerField(
        "savollar soni",
        null=True,
        blank=True,
        default=25,
        help_text="Har urinishda bazadan shuncha savol tasodifiy tanlanadi. Bo'sh — barchasi.",
    )

    class Meta:
        verbose_name = "bo'lim testi"
        verbose_name_plural = "bo'lim testlari"

    def __str__(self):
        return self.title or self.module.title


class Question(Ordered):
    quiz = models.ForeignKey(Quiz, verbose_name="test", on_delete=models.CASCADE, related_name="questions")
    text = models.TextField("savol")

    class Meta(Ordered.Meta):
        verbose_name = "savol"
        verbose_name_plural = "savollar"

    def __str__(self):
        return self.text[:80]


class Option(Ordered):
    question = models.ForeignKey(Question, verbose_name="savol", on_delete=models.CASCADE, related_name="options")
    text = models.CharField("variant", max_length=500)
    is_correct = models.BooleanField("to'g'ri", default=False)

    class Meta(Ordered.Meta):
        verbose_name = "variant"
        verbose_name_plural = "variantlar"

    def __str__(self):
        return self.text


class Review(BaseModel):
    course = models.ForeignKey(Course, verbose_name="kurs", on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="nomzod",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="course_reviews",
    )
    author = models.CharField("muallif", max_length=255)
    rating = models.PositiveSmallIntegerField(
        "baho", validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    text = models.TextField("sharh")
    is_published = models.BooleanField("saytda ko'rinadi", default=True)

    class Meta:
        verbose_name = "sharh"
        verbose_name_plural = "sharhlar"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.author} — {self.rating}"
