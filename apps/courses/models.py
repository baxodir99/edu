"""Kurs kontenti: kurs (o'qitish dasturi) → bo'limlar → darslar (7 tur) va bo'lim testi.

EduFlow spetsifikatsiyasi, 4.2–4.4. Farqlari (foydalanuvchi qarori, 2026-12-12/14):
- versiyalash (Content/ContentRelease, linked/copy) YO'Q — kurs oldindan tuziladigan
  dastur, tahrir darhol barcha guruhlarga tushadi;
- narx kursda (dastur yaratilganda), guruhda emas;
- jonli dars vaqti va havolasi guruhda (guruhlar har xil) — bu yerda faqat davomiyligi;
- muhokama (discussion) turi yo'q.

Har dars turining materiali alohida jadvalda (OneToOne, `lesson` — PK). Dars turi
yaratilgandan keyin o'zgarmaydi (progress dars id'siga bog'lanadi).
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

import nh3

from apps.common.models import BaseModel

VIDEO_EXTENSIONS = ["mp4", "webm"]
AUDIO_EXTENSIONS = ["mp3", "m4a", "ogg", "wav", "webm"]
IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
PDF_EXTENSIONS = ["pdf"]
TASK_FILE_EXTENSIONS = ["pdf", "zip", "docx", "doc", "txt"]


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
        limit_choices_to={"kind": "staff"},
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
    show_on_landing = models.BooleanField(
        "bosh sahifada", default=False, help_text="Saytdagi \"Professional mentorlar\" blokida ko'rinadi.")
    order = models.PositiveIntegerField("tartib", default=0, help_text="Bosh sahifada kichigi oldinda.")

    class Meta:
        verbose_name = "mentor"
        verbose_name_plural = "mentorlar"
        ordering = ("order", "name")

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
    price = models.PositiveIntegerField(
        "narxi (so'm)", default=0, help_text="Butun son, so'mda. Guruhdagi invoice shu narxda. 0 — bepul."
    )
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


class LessonType(models.TextChoices):
    TEXT = "text", "Matn"
    PDF = "pdf", "PDF"
    SLIDES = "slides", "Slaydlar"
    ZOOM = "zoom", "Jonli dars (Zoom)"
    ZOOM_VIDEO = "zoom_video", "Video dars"
    QUIZ = "quiz", "Kichik test"
    TASK = "task", "Topshiriq"


class Lesson(Ordered):
    """Bo'limdagi bitta qadam. Mazmuni turiga qarab alohida jadvalda (`material`)."""

    module = models.ForeignKey(Module, verbose_name="bo'lim", on_delete=models.CASCADE, related_name="lessons")
    type = models.CharField("turi", max_length=12, choices=LessonType.choices)
    title = models.CharField("nomi", max_length=255)
    duration_min = models.PositiveIntegerField(
        "davomiyligi (daqiqa)", default=10, help_text="Taxminiy ish vaqti — kurs rejasida ko'rinadi."
    )

    class Meta(Ordered.Meta):
        verbose_name = "dars"
        verbose_name_plural = "darslar"

    def __str__(self):
        return f"{self.get_type_display()}: {self.title}"

    @property
    def material(self):
        """Turiga mos material (yoki None — hali kiritilmagan)."""
        name = MATERIAL_RELATION.get(self.type)
        if name is None:
            return None
        if name == "slides":
            return list(self.slides.all()) or None
        try:
            return getattr(self, name)
        except models.ObjectDoesNotExist:
            return None


MATERIAL_RELATION = {
    LessonType.TEXT: "text",
    LessonType.PDF: "pdf",
    LessonType.SLIDES: "slides",
    LessonType.ZOOM: "zoom",
    LessonType.ZOOM_VIDEO: "video",
    LessonType.QUIZ: "quiz",
    LessonType.TASK: "assignment",
}


class Material(models.Model):
    """Har tur materialining asosi: PK — dars."""

    class Meta:
        abstract = True

    def __str__(self):
        return str(self.lesson)


SAFE_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "h2", "h3", "h4", "ul", "ol", "li",
    "blockquote", "a", "img", "table", "thead", "tbody", "tr", "th", "td", "hr", "div", "span",
    "pre", "code",
}


def clean_html(html):
    """Admin kiritgan HTML'dan xavfli narsalarni (script, on*-atributlar) olib tashlaydi."""
    return nh3.clean(html or "", tags=SAFE_TAGS, link_rel="noopener noreferrer")


class LessonText(Material):
    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="text")
    body_html = models.TextField("matn")
    read_min = models.PositiveIntegerField("o'qish vaqti (daqiqa)", default=10)

    class Meta:
        verbose_name = "matn"
        verbose_name_plural = "matnlar"

    def save(self, *args, **kwargs):
        self.body_html = clean_html(self.body_html)
        super().save(*args, **kwargs)


def count_pdf_pages(file):
    from pypdf import PdfReader

    file.seek(0)
    try:
        return len(PdfReader(file).pages)
    finally:
        file.seek(0)


class LessonPdf(Material):
    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="pdf")
    file = models.FileField("PDF fayl", upload_to="lessons/pdf/", validators=[FileExtensionValidator(PDF_EXTENSIONS)])
    page_count = models.PositiveIntegerField("sahifalar soni", default=0, editable=False)
    downloadable = models.BooleanField("yuklab olish mumkin", default=False)

    class Meta:
        verbose_name = "PDF"
        verbose_name_plural = "PDF'lar"

    def clean(self):
        if self.file:
            try:
                self.page_count = count_pdf_pages(self.file)
            except Exception:  # noqa: BLE001 — buzilgan / shifrlangan PDF
                raise ValidationError({"file": "PDF o'qilmadi — fayl buzilgan yoki parol bilan himoyalangan."})

    def save(self, *args, **kwargs):
        if self.file and not self.page_count:
            self.page_count = count_pdf_pages(self.file)
        super().save(*args, **kwargs)


class Slide(Ordered):
    lesson = models.ForeignKey(Lesson, verbose_name="dars", on_delete=models.CASCADE, related_name="slides")
    image = models.ImageField("rasm", upload_to="lessons/slides/", validators=[FileExtensionValidator(IMAGE_EXTENSIONS)])
    note = models.TextField("izoh", blank=True)

    class Meta(Ordered.Meta):
        verbose_name = "slayd"
        verbose_name_plural = "slaydlar"

    def __str__(self):
        return f"{self.lesson} — {self.order}"


class LessonZoom(Material):
    """Jonli dars: kurs darajasida faqat davomiyligi va rejasi.

    Sanasi, havolasi, kodi va yozuvi — har guruhda alohida (6-bosqich).
    """

    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="zoom")
    duration_min = models.PositiveIntegerField("davomiyligi (daqiqa)", default=90)
    agenda = models.TextField("dars rejasi", blank=True)

    class Meta:
        verbose_name = "jonli dars"
        verbose_name_plural = "jonli darslar"


class VideoSource(models.TextChoices):
    UPLOAD = "upload", "Fayl yuklandi"
    URL = "url", "Tashqi havola"


class LessonVideo(Material):
    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="video")
    source = models.CharField("manbasi", max_length=6, choices=VideoSource.choices, default=VideoSource.UPLOAD)
    file = models.FileField(
        "video fayl", upload_to="lessons/videos/", blank=True, validators=[FileExtensionValidator(VIDEO_EXTENSIONS)]
    )
    url = models.URLField("video havola", blank=True)
    poster = models.ImageField(
        "muqova kadri", upload_to="lessons/posters/", blank=True, validators=[FileExtensionValidator(IMAGE_EXTENSIONS)]
    )
    duration_sec = models.PositiveIntegerField(
        "uzunligi (soniya)", validators=[MinValueValidator(1)], help_text="Ko'rilgan foiz shundan hisoblanadi."
    )
    min_watch_pct = models.PositiveIntegerField(
        "kamida ko'rish (%)", default=95, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    no_seek = models.BooleanField("oldinga o'tkazib bo'lmaydi", default=True)

    class Meta:
        verbose_name = "video"
        verbose_name_plural = "videolar"

    def clean(self):
        if self.source == VideoSource.UPLOAD and not self.file:
            raise ValidationError({"file": "Video faylni yuklang."})
        if self.source == VideoSource.URL and not self.url:
            raise ValidationError({"url": "Video havolasini kiriting."})


class LessonQuiz(Material):
    """Dars ichidagi kichik test (MultiQuiz). `pass_score` dan past bo'lsa talaba qayta yechadi
    (foydalanuvchi qarori, 2026-12-14 — spetsdagi "topshirsa bas" emas)."""

    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="quiz")
    instructions = models.CharField("ko'rsatma", max_length=500, blank=True)
    pass_score = models.PositiveIntegerField(
        "o'tish bali (%)", default=70, validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Shundan past bo'lsa talaba qayta yechadi; keyingi dars o'tgandan keyin ochiladi.",
    )
    show_answers = models.BooleanField("o'tgach to'g'ri javoblarni ko'rsatish", default=True)
    retake = models.BooleanField("o'tgandan keyin ham qayta yechish mumkin", default=False,
                                 help_text="O'tolmagan talaba har doim qayta yechadi.")

    class Meta:
        verbose_name = "kichik test"
        verbose_name_plural = "kichik testlar"


class QuizQuestionKind(models.TextChoices):
    SINGLE = "single", "Bitta javob"
    MULTI = "multi", "Bir nechta javob"
    MATCH = "match", "Moslashtirish"
    SHORT = "short", "Qisqa javob"


class QuizQuestion(Ordered):
    quiz = models.ForeignKey(LessonQuiz, verbose_name="kichik test", on_delete=models.CASCADE, related_name="questions")
    kind = models.CharField("turi", max_length=6, choices=QuizQuestionKind.choices, default=QuizQuestionKind.SINGLE)
    text = models.TextField("savol")
    explain = models.TextField("izoh (topshirgach)", blank=True)
    answer_text = models.CharField(
        "to'g'ri javob (qisqa javob uchun)", max_length=255, blank=True,
        help_text="Katta-kichik harf va bo'shliqlar hisobga olinmaydi.",
    )

    class Meta(Ordered.Meta):
        verbose_name = "kichik test savoli"
        verbose_name_plural = "kichik test savollari"

    def __str__(self):
        return self.text[:80]

    def clean(self):
        if self.kind == QuizQuestionKind.SHORT and not self.answer_text.strip():
            raise ValidationError({"answer_text": "Qisqa javobli savol uchun to'g'ri javobni yozing."})


class QuizOption(Ordered):
    question = models.ForeignKey(QuizQuestion, verbose_name="savol", on_delete=models.CASCADE, related_name="options")
    text = models.CharField("variant", max_length=500)
    is_correct = models.BooleanField("to'g'ri", default=False)
    match_key = models.CharField(
        "juftligi (moslashtirish)", max_length=255, blank=True,
        help_text="Moslashtirishda: chap tomon — variant matni, o'ng tomon — shu maydon.",
    )

    class Meta(Ordered.Meta):
        verbose_name = "variant"
        verbose_name_plural = "variantlar"

    def __str__(self):
        return self.text


DEFAULT_LEVELS = "A2, B1, B2, C1"


def level_list(value):
    return [level.strip() for level in (value or "").split(",") if level.strip()]


class LessonAssignment(Material):
    """Topshiriq: qismlar (namuna yozuv/rasm/fayl) — talaba har qismga daraja va izoh yuboradi."""

    lesson = models.OneToOneField(Lesson, verbose_name="dars", primary_key=True, on_delete=models.CASCADE, related_name="assignment")
    instructions = models.TextField("topshiriq sharti", blank=True)
    levels = models.CharField(
        "darajalar", max_length=100, default=DEFAULT_LEVELS, help_text="Vergul bilan, pastdan yuqoriga."
    )
    needs_review = models.BooleanField(
        "mentor qabul qilishi shart", default=False,
        help_text="Mentor javobni ko'rib \"qabul qilindi\" yoki \"qaytarildi\" deydi. Zanjir kutmaydi: "
                  "javob yuborilgach keyingi dars ochiladi (foydalanuvchi qarori, 2026-12-14).",
    )
    max_file_mb = models.PositiveIntegerField("qism fayllari chegarasi (MB)", default=500)

    class Meta:
        verbose_name = "topshiriq"
        verbose_name_plural = "topshiriqlar"

    @property
    def level_list(self):
        return level_list(self.levels)

    def clean(self):
        if len(self.level_list) < 2:
            raise ValidationError({"levels": "Kamida ikkita daraja kerak (masalan: A2, B1, B2, C1)."})


class AssignmentPart(Ordered):
    assignment = models.ForeignKey(
        LessonAssignment, verbose_name="topshiriq", on_delete=models.CASCADE, related_name="parts"
    )
    title = models.CharField("nomi", max_length=255)
    instruction = models.TextField("ko'rsatma", blank=True)
    expert_level = models.CharField(
        "ekspert bahosi", max_length=10, blank=True,
        help_text="Talaba javob yubormaguncha hech qachon ko'rsatilmaydi.",
    )

    class Meta(Ordered.Meta):
        verbose_name = "topshiriq qismi"
        verbose_name_plural = "topshiriq qismlari"

    def __str__(self):
        return self.title

    def clean(self):
        if self.expert_level and self.assignment_id and self.expert_level not in self.assignment.level_list:
            raise ValidationError({"expert_level": f"Darajalardan biri bo'lsin: {self.assignment.levels}."})


class MediaKind(models.TextChoices):
    AUDIO = "audio", "Audio"
    VIDEO = "video", "Video"
    IMAGE = "image", "Rasm"
    FILE = "file", "Fayl (yuklab olish)"


MEDIA_EXTENSIONS = {
    MediaKind.AUDIO: AUDIO_EXTENSIONS,
    MediaKind.VIDEO: VIDEO_EXTENSIONS,
    MediaKind.IMAGE: IMAGE_EXTENSIONS,
    MediaKind.FILE: TASK_FILE_EXTENSIONS,
}


class PartMedia(Ordered):
    part = models.ForeignKey(AssignmentPart, verbose_name="qism", on_delete=models.CASCADE, related_name="media")
    kind = models.CharField("turi", max_length=5, choices=MediaKind.choices)
    file = models.FileField("fayl", upload_to="lessons/tasks/")

    class Meta(Ordered.Meta):
        verbose_name = "qism fayli"
        verbose_name_plural = "qism fayllari"

    def __str__(self):
        return self.file.name.rsplit("/", 1)[-1] if self.file else self.get_kind_display()

    def clean(self):
        if self.file and self.kind:
            extension = self.file.name.rsplit(".", 1)[-1].lower()
            allowed = MEDIA_EXTENSIONS[self.kind]
            if extension not in allowed:
                raise ValidationError({"file": f"{self.get_kind_display()} uchun: {', '.join(allowed)}."})
            limit = self.part.assignment.max_file_mb if self.part_id else None
            if limit and self.file.size > limit * 1024 * 1024:
                raise ValidationError({"file": f"Fayl {limit} MB dan katta bo'lmasin."})


class Exam(BaseModel):
    """Bo'lim nazorati (modul testi) YOKI kursning yakuniy imtihoni (10b) — bittasi: `module` yoki `course`.

    Bo'lim testi talaba ilovasida `quiz` deb ataladi (`examId` = quizId); doim faqat test qismi.
    Yakuniy imtihon (foydalanuvchi qarori, 2026-12-16): test qismi (`has_test`, shu bank) va/yoki namunalarni
    baholash qismi (`has_samples`, `samples`) — ikkalasi bo'lsa har birining o'z o'tish bali, ikkalasidan ham
    o'tish shart. Namuna balli: aniq mos — 1, bir pog'ona farq — `near_points`, undan ko'p — 0;
    ball = yig'indi / namunalar × 100%. Qayta ko'rish sikli YO'Q: urinishlar tugasa "o'tolmadi",
    admin qo'shimcha urinish beradi (`learning.ExamGrant`).
    """

    module = models.OneToOneField(Module, verbose_name="bo'lim", on_delete=models.CASCADE, related_name="exam",
                                  null=True, blank=True)
    course = models.OneToOneField(Course, verbose_name="kurs (yakuniy imtihon)", on_delete=models.CASCADE,
                                  related_name="final_exam", null=True, blank=True)
    title = models.CharField("nomi", max_length=255, blank=True, help_text="Bo'sh bo'lsa bo'lim nomi.")
    question_count = models.PositiveIntegerField(
        "savollar soni", default=25, validators=[MinValueValidator(1)],
        help_text="Har urinishda bankdagi faol savollardan shuncha tasodifiy tanlanadi.",
    )
    time_limit_min = models.PositiveIntegerField("vaqt (daqiqa)", default=30, validators=[MinValueValidator(1)])
    attempts = models.PositiveIntegerField(
        "urinishlar soni", default=3, validators=[MinValueValidator(1)],
        help_text="Tugasa — bo'lim materiallarini qayta ko'radi va yana shuncha urinish beriladi.",
    )
    pass_score = models.PositiveIntegerField(
        "o'tish bali (%)", default=70, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    shuffle_questions = models.BooleanField("savollarni aralashtirish", default=True)
    shuffle_options = models.BooleanField("variantlarni aralashtirish", default=True)
    no_return = models.BooleanField("javob berilgan savolga qaytib bo'lmaydi", default=True)
    # yakuniy imtihon qismlari (bo'lim testida doim: test bor, namunalar yo'q)
    has_test = models.BooleanField("test qismi", default=True)
    has_samples = models.BooleanField("namunalarni baholash qismi", default=False)
    sample_count = models.PositiveIntegerField(
        "namunalar soni", default=0, help_text="Har urinishda faol namunalardan shuncha tasodifiy; 0 — hammasi.")
    sample_pass_score = models.PositiveIntegerField(
        "namunalar o'tish bali (%)", default=70, validators=[MinValueValidator(1), MaxValueValidator(100)])
    near_points = models.DecimalField(
        "bir pog'ona farq uchun ball", max_digits=3, decimal_places=2, default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
        help_text="Aniq mos — 1, bir pog'ona farq — shu ball, undan ko'p — 0.")
    levels = models.CharField("darajalar", max_length=100, default=DEFAULT_LEVELS,
                              help_text="Namunalar uchun, vergul bilan, pastdan yuqoriga.")

    class Meta:
        verbose_name = "bo'lim testi / yakuniy imtihon"
        verbose_name_plural = "bo'lim testlari va yakuniy imtihonlar"
        constraints = [
            models.CheckConstraint(
                condition=(Q(module__isnull=False, course__isnull=True) | Q(module__isnull=True, course__isnull=False)),
                name="exam_module_or_course"),
        ]

    def __str__(self):
        if self.is_final:
            return self.title or f"Yakuniy imtihon — {self.course.title}"
        return self.title or self.module.title

    @property
    def is_final(self):
        return self.course_id is not None

    @property
    def level_list(self):
        return level_list(self.levels)

    def clean(self):
        if self.is_final:
            if not (self.has_test or self.has_samples):
                raise ValidationError({"has_test": "Kamida bitta qism bo'lsin: test yoki namunalarni baholash."})
            if self.has_samples and len(self.level_list) < 2:
                raise ValidationError({"levels": "Kamida ikkita daraja kerak (masalan: A2, B1, B2, C1)."})


class Difficulty(models.TextChoices):
    EASY = "easy", "Oson"
    MEDIUM = "medium", "O'rta"
    HARD = "hard", "Qiyin"


class ExamQuestion(Ordered):
    exam = models.ForeignKey(Exam, verbose_name="test", on_delete=models.CASCADE, related_name="bank")
    text = models.TextField("savol")
    difficulty = models.CharField("qiyinligi", max_length=6, choices=Difficulty.choices, default=Difficulty.MEDIUM)
    active = models.BooleanField("faol", default=True, help_text="Nofaol savol urinishlarga tushmaydi.")

    class Meta(Ordered.Meta):
        verbose_name = "test savoli"
        verbose_name_plural = "test savollari (bank)"

    def __str__(self):
        return self.text[:80]


class ExamOption(Ordered):
    question = models.ForeignKey(ExamQuestion, verbose_name="savol", on_delete=models.CASCADE, related_name="options")
    text = models.CharField("variant", max_length=500)
    is_correct = models.BooleanField("to'g'ri", default=False)

    class Meta(Ordered.Meta):
        verbose_name = "variant"
        verbose_name_plural = "variantlar"

    def __str__(self):
        return self.text


class ExamSample(Ordered):
    """Yakuniy imtihon namunasi (yozuv/rasm/fayl): talaba darajasini baholaydi. `expert_level` — rasmiy baho,
    talabaga HECH QACHON ko'rsatilmaydi (bo'lim testidagi to'g'ri javob kabi; qayta topshirishda ko'chirmasin)."""

    exam = models.ForeignKey(Exam, verbose_name="imtihon", on_delete=models.CASCADE, related_name="samples")
    title = models.CharField("nomi", max_length=255)
    instruction = models.TextField("ko'rsatma", blank=True)
    expert_level = models.CharField("rasmiy baho", max_length=10)
    active = models.BooleanField("faol", default=True, help_text="Nofaol namuna urinishlarga tushmaydi.")

    class Meta(Ordered.Meta):
        verbose_name = "imtihon namunasi"
        verbose_name_plural = "imtihon namunalari"

    def __str__(self):
        return self.title

    def clean(self):
        if self.exam_id and self.expert_level not in self.exam.level_list:
            raise ValidationError({"expert_level": f"Darajalardan biri: {', '.join(self.exam.level_list)}."})


class SampleMedia(Ordered):
    sample = models.ForeignKey(ExamSample, verbose_name="namuna", on_delete=models.CASCADE, related_name="media")
    kind = models.CharField("turi", max_length=5, choices=MediaKind.choices)
    file = models.FileField("fayl", upload_to="exams/samples/")

    class Meta(Ordered.Meta):
        verbose_name = "namuna fayli"
        verbose_name_plural = "namuna fayllari"

    def __str__(self):
        return self.file.name.rsplit("/", 1)[-1] if self.file else self.get_kind_display()

    def clean(self):
        if self.file and self.kind:
            extension = self.file.name.rsplit(".", 1)[-1].lower()
            allowed = MEDIA_EXTENSIONS[self.kind]
            if extension not in allowed:
                raise ValidationError({"file": f"{self.get_kind_display()} uchun: {', '.join(allowed)}."})


class Review(BaseModel):
    course = models.ForeignKey(Course, verbose_name="kurs", on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="talaba",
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
