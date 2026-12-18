"""Ko'rish va sinash uchun namuna ma'lumot: 3 kurs (bo'limlar, 7 turdagi darslar, testlar, sharhlar),
guruhlar, to'qima talabalar va turli holatdagi arizalar.

    venv/Scripts/python.exe manage.py seed_demo            # bo'sh bazaga
    venv/Scripts/python.exe manage.py seed_demo --reset    # mavjud kurs kontentini o'chirib, qaytadan

Faqat DEBUG=True da ishlaydi (serverda tasodifan ishga tushmasin); kerak bo'lsa --force.
Rasmlar, PDF, slaydlar va audio shu yerda generatsiya qilinadi; videolar — Pexels'dagi ochiq kliplar.
Shaxslar to'qima.
"""
import io
import math
import random
import struct
import wave

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Kind, User
from apps.admissions import demo as admissions_demo
from apps.certificates import demo as certificates_demo
from apps.discussions import demo as discussions_demo
from apps.learning import demo as learning_demo
from apps.admissions.models import Application
from apps.courses.models import (
    AssignmentPart, Course, CourseAccess, Difficulty, Exam, ExamOption, ExamQuestion, ExamSample, Lesson,
    LessonAssignment, LessonPdf, LessonQuiz, LessonText, LessonType, LessonVideo, LessonZoom, Mentor,
    Module, PartMedia, QuizOption, QuizQuestion, Requirement, Review, SampleMedia, Slide,
)

from . import demo_content as demo

MENTOR_PASSWORD = "Mentor#2026"
FONT_CANDIDATES = ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]


def _font(size):
    from PIL import ImageFont

    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hex(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _gradient(size, top, bottom):
    from PIL import Image

    width, height = size
    image = Image.new("RGB", size)
    a, b = _hex(top), _hex(bottom)
    for y in range(height):
        t = y / max(height - 1, 1)
        row = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
        image.paste(row, (0, y, width, y + 1))
    return image


def _wrap(draw, text, font, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def make_cover(title, category, colors):
    from PIL import ImageDraw

    image = _gradient((1280, 800), *colors)
    draw = ImageDraw.Draw(image)
    for i in range(6):  # bezak: shaffof doiralar
        r = 120 + i * 60
        draw.ellipse((980 - r, 120 - r, 980 + r, 120 + r), outline=(255, 255, 255), width=2)
    draw.text((80, 90), category.upper(), font=_font(40), fill=(255, 255, 255))
    y = 420
    for line in _wrap(draw, title, _font(78), 1100)[:3]:
        draw.text((80, y), line, font=_font(78), fill=(255, 255, 255))
        y += 96
    return _png(image)


def make_avatar(name, colors):
    from PIL import ImageDraw

    image = _gradient((400, 400), *colors)
    draw = ImageDraw.Draw(image)
    initials = "".join(part[0] for part in name.split()[:2]).upper()
    font = _font(150)
    box = draw.textbbox((0, 0), initials, font=font)
    draw.text(((400 - box[2] - box[0]) / 2, (400 - box[3] - box[1]) / 2), initials,
              font=font, fill=(255, 255, 255))
    return _png(image)


def _png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return ContentFile(buffer.getvalue())


def make_audio(seconds=6, base=220):
    """Qisqa ohang (WAV) — pleyer ishlashini ko'rish uchun; haqiqiy yozuv o'rnida."""
    rate = 16000
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        frames = bytearray()
        for n in range(rate * seconds):
            t = n / rate
            freq = base * (1 + 0.25 * math.sin(2 * math.pi * 0.5 * t))
            fade = min(1, t * 4, (seconds - t) * 4)
            frames += struct.pack("<h", int(9000 * fade * math.sin(2 * math.pi * freq * t)))
        out.writeframes(bytes(frames))
    return ContentFile(buffer.getvalue())


def make_slide(title, bullets, colors, number):
    from PIL import ImageDraw

    image = _gradient((1280, 720), *colors)
    draw = ImageDraw.Draw(image)
    draw.text((70, 60), f"{number:02d}", font=_font(36), fill=(255, 255, 255))
    y = 150
    for line in _wrap(draw, title, _font(60), 1140)[:2]:
        draw.text((70, y), line, font=_font(60), fill=(255, 255, 255))
        y += 76
    y += 30
    for bullet in bullets:
        for i, line in enumerate(_wrap(draw, bullet, _font(34), 1060)[:2]):
            draw.text((70, y), ("•  " if i == 0 else "    ") + line, font=_font(34), fill=(255, 255, 255))
            y += 46
        y += 14
    return _png(image)


def make_pdf(title, paragraphs):
    """Bir necha sahifali PDF (Pillow) — har xatboshi alohida sahifada."""
    from PIL import Image, ImageDraw

    pages = []
    for number, text in enumerate([None, *paragraphs], start=1):
        page = Image.new("RGB", (1240, 1754), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((0, 0, 1240, 14), fill=(124, 58, 237))
        if text is None:
            y = 600
            for line in _wrap(draw, title, _font(64), 1040):
                draw.text((100, y), line, font=_font(64), fill=(30, 30, 30))
                y += 84
            draw.text((100, y + 40), "O'quv qo'llanma", font=_font(36), fill=(110, 110, 110))
        else:
            y = 140
            for line in _wrap(draw, text, _font(34), 1040):
                draw.text((100, y), line, font=_font(34), fill=(40, 40, 40))
                y += 50
        draw.text((1080, 1660), str(number), font=_font(28), fill=(140, 140, 140))
        pages.append(page)
    buffer = io.BytesIO()
    pages[0].save(buffer, format="PDF", save_all=True, append_images=pages[1:])
    return ContentFile(buffer.getvalue())


def text_html(title, paragraphs, callout):
    """Admin muharriri (Trix) formatida: xatboshilar `<div>` ichida `<br><br>` bilan."""
    body = "<br><br>".join(p.format(title=title) for p in paragraphs)
    return (f"<h3>{title}</h3><div>{body}</div>"
            f"<blockquote><strong>{callout[0]}.</strong> {callout[1]}</blockquote>")


class Command(BaseCommand):
    help = "Namuna kurs kontenti (faqat lokal / test server uchun)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Mavjud kurslar va mentorlarni o'chirish")
        parser.add_argument("--force", action="store_true", help="DEBUG=False bo'lsa ham ishlatish")

    def handle(self, *args, reset, force, **options):
        if not settings.DEBUG and not force:
            raise CommandError("DEBUG=False — namuna ma'lumot yozilmadi. Test serverda bo'lsa: --force.")
        self.random = random.Random(2026)
        with transaction.atomic():
            if reset:
                admissions_demo.clear()
                Course.objects.all().delete()
                Mentor.objects.all().delete()
            elif Course.objects.exists():
                raise CommandError("Bazada kurs bor. Qaytadan to'ldirish uchun: --reset.")
            mentors = [self.make_mentor(data, order) for order, data in enumerate(demo.MENTORS, 1)]
            courses = []
            courses.append(self.make_course(
                title="Gapirish (speaking) ko'nikmasini baholash",
                category="Gapirish", mentor=mentors[0], hours=36, order=1, price=1_200_000,
                summary="Multilevel imtihonida gapirish ko'nikmasini CEFR mezonlari, band descriptorlar va rubrikalar asosida xolis baholash.",
                modules=demo.SPEAKING_MODULES, video=demo.VIDEOS[0], colors=demo.MENTORS[0]["colors"],
            ))
            self.add_final(courses[0])
            courses.append(self.make_course(
                title="Yozish (writing) ko'nikmasini baholash",
                category="Yozish", mentor=mentors[1], hours=36, order=2, price=1_500_000,
                summary="Yozma ishlarni milliy tizim mezonlari bo'yicha baholash, moderatsiya va asoslangan feedback berish.",
                modules=demo.WRITING_MODULES, video=demo.VIDEOS[1], colors=demo.MENTORS[1]["colors"],
            ))
            courses.append(self.make_course(
                title="Test topshiriqlarini tuzish asoslari",
                category="Test tuzish", mentor=mentors[2], hours=8, order=3,
                access=CourseAccess.OPEN,
                summary="Tekin ochiq kurs: test topshirig'ining tuzilishi, distraktorlar va ekspertiza.",
                modules=demo.FREE_MODULES, video=demo.VIDEOS[0], colors=demo.MENTORS[2]["colors"],
            ))
            admin = User.objects.filter(is_superuser=True).first()
            groups, candidates = admissions_demo.seed(courses, admin)
            learning_demo.seed()
            discussions_demo.seed()
            certificates_demo.seed(admin)
        self.stdout.write(self.style.SUCCESS(
            f"Tayyor: {Course.objects.count()} kurs, {Module.objects.count()} bo'lim, "
            f"{Lesson.objects.count()} dars, {ExamQuestion.objects.count()} test savoli. "
            f"Mentor akkauntlari: {', '.join(m['phone'] for m in demo.MENTORS)} / {MENTOR_PASSWORD}\n"
            f"Guruhlar: {len(groups)}, arizalar: {Application.objects.count()}. "
            f"Talabalar: {candidates[0].phone}-{candidates[-1].phone} / {admissions_demo.CANDIDATE_PASSWORD}"
        ))

    def make_mentor(self, data, order=0):
        user, _ = User.objects.get_or_create(
            phone=data["phone"], defaults={"full_name": data["name"], "kind": Kind.STAFF}
        )
        # admin panelga email kodi bilan kiradi (to'qima manzil)
        user.email = f"mentor{data['phone'][-2:]}@edu.test"
        user.role = None                 # mentorlik — guruhga biriktirish (admissions demo), rol emas
        user.set_password(MENTOR_PASSWORD)
        user.save()
        mentor = Mentor.objects.create(user=user, name=data["name"], position=data["position"], bio=data["bio"],
                                       show_on_landing=True, order=order)    # bosh sahifada
        mentor.photo.save(f"mentor-{data['phone']}.png", make_avatar(data["name"], data["colors"]))
        return mentor

    def make_course(self, *, title, category, mentor, hours, order, summary, modules, video, colors,
                    access=CourseAccess.GROUP, price=0):
        paid = access == CourseAccess.GROUP
        course = Course.objects.create(
            title=title, category=category, access=access, price=price, mentor=mentor, hours=hours, order=order,
            summary=summary, intro_video_url=video, is_published=True,
            description="\n\n".join([
                f"Kurs {category.lower()} yo'nalishida baholovchilar malakasini oshirishga qaratilgan. "
                "Unda zamonaviy baholash yondashuvlari va xalqaro tajriba o'rganiladi.",
                "Tinglovchilar CEFR standartlari, band descriptorlar, baholovchilar o'rtasidagi ishonchlilik "
                "va kalibrlash jarayonlari bilan amalda tanishadilar.",
                "Kurs video darslar, o'quv materiallari, real javoblar asosidagi baholash mashqlari va "
                + ("jonli onlayn mashg'ulotlardan iborat." if paid else "mustaqil topshiriqlardan iborat."),
            ]),
            outcomes="\n".join([
                "Baholash tamoyillari va mezonlarini chuqur o'zlashtirish",
                "Rubrika va band descriptorlar asosida xolis baho qo'yish",
                "Baholovchilar o'rtasidagi tafovutlarni kamaytirish",
                "Asoslangan va konstruktiv izoh yozish",
            ]),
            topics="CEFR\nRubrika\nBand descriptor\nKalibrlash\nInter-rater ishonchlilik",
        )
        course.cover.save(f"cover-{order}.png", make_cover(title, category, colors))
        Requirement.objects.create(course=course, order=1, kind="knowledge",
                                   text="Chet tili o'qituvchisi, metodist yoki baholovchi-ekspert")
        Requirement.objects.create(course=course, order=2, kind="equipment",
                                   text="Kompyuter, quloqchin, mikrofon va barqaror internet")
        for index, (module_title, videos) in enumerate(modules, start=1):
            self.make_module(course, index, module_title, videos, video, paid)
        for author, rating, text in self.random.sample(demo.REVIEWS, 4 if paid else 2):
            Review.objects.create(course=course, author=author, rating=rating, text=text)
        return course

    def make_module(self, course, index, title, video_titles, video, paid):
        module = Module.objects.create(course=course, order=index, title=title,
                                       duration_label=f"{2 + index % 2} soat" if paid else "")
        colors = demo.MENTORS[(course.order - 1) % len(demo.MENTORS)]["colors"]
        order = 0

        def lesson(type_, lesson_title, minutes):
            nonlocal order
            order += 1
            return Lesson.objects.create(module=module, order=order, type=type_, title=lesson_title,
                                         duration_min=minutes)

        for title_ in video_titles:
            seconds = self.random.choice([480, 610, 765, 840, 910])
            item = lesson(LessonType.ZOOM_VIDEO, title_, round(seconds / 60))
            LessonVideo.objects.create(lesson=item, source="url", url=video, duration_sec=seconds)
        reading = lesson(LessonType.TEXT, f"O'qish materiali: {title.lower()}", 15)
        LessonText.objects.create(lesson=reading, read_min=15, body_html=text_html(
            reading.title, demo.PARAGRAPHS, self.random.choice(demo.CALLOUTS)))
        if index % 2:
            handout = lesson(LessonType.PDF, f"Qo'llanma: {title.lower()}", 20)
            pdf = LessonPdf(lesson=handout, downloadable=index == 1)
            pdf.file.save(f"qollanma-{handout.pk}.pdf",
                          make_pdf(title, [p.format(title=title) for p in demo.PARAGRAPHS]), save=False)
            pdf.save()
        else:
            deck = lesson(LessonType.SLIDES, f"Taqdimot: {title.lower()}", 10)
            slides = [(title, ["Bo'lim rejasi"] + list(video_titles))] + [
                (t, demo.SLIDE_BULLETS[(index + n) % len(demo.SLIDE_BULLETS)]) for n, t in enumerate(video_titles)]
            for number, (slide_title, bullets) in enumerate(slides, start=1):
                slide = Slide(lesson=deck, order=number, note=f"{number}-slayd izohi")
                slide.image.save(f"slayd-{deck.pk}-{number}.png", make_slide(slide_title, bullets, colors, number),
                                 save=False)
                slide.save()
        self.add_check(lesson(LessonType.QUIZ, "O'zingizni tekshiring", 5), index)
        if paid:
            self.add_rating(lesson(LessonType.TASK, "Namunalarni baholash", 20), index)
            self.add_homework(lesson(LessonType.TASK, "Uyga vazifa: bahoni asoslash", 30), index)
            live = lesson(LessonType.ZOOM, "Jonli mashg'ulot: savol-javob", 90)
            LessonZoom.objects.create(lesson=live, duration_min=90, agenda=demo.LIVE_AGENDA)
        self.add_exam(module)

    def add_check(self, lesson, index):
        quiz = LessonQuiz.objects.create(lesson=lesson, instructions="Dars bo'yicha qisqa tekshiruv. Ball o'tishga ta'sir qilmaydi.")
        for q_order, item in enumerate(demo.CHECK_QUESTIONS, start=1):
            question = QuizQuestion.objects.create(quiz=quiz, order=q_order, kind=item["kind"], text=item["text"],
                                                   explain=item.get("explain", ""), answer_text=item.get("answer", ""))
            options = list(item.get("options", []))
            if item["kind"] != "match":
                self.random.shuffle(options)
            for o_order, option in enumerate(options, start=1):
                text, correct, *rest = option
                QuizOption.objects.create(question=question, order=o_order, text=text, is_correct=correct,
                                          match_key=rest[0] if rest else "")

    def add_rating(self, lesson, index):
        assignment = LessonAssignment.objects.create(
            lesson=lesson, levels="A2, B1, B2, C1",
            instructions="Har bir yozuvni tinglang va CEFR darajasini belgilang. Bahoingizni qisqa izoh bilan asoslang. "
                         "Javob yuborilgach ekspert bahosi ko'rsatiladi.")
        for n in range(2):
            i = (index + n) % len(demo.SAMPLE_PROMPTS)
            part = AssignmentPart.objects.create(assignment=assignment, order=n + 1, title=f"Namuna {n + 1}",
                                                 instruction=demo.SAMPLE_PROMPTS[i], expert_level=demo.EXPERT_LEVELS[i])
            media = PartMedia(part=part, kind="audio", order=1)
            media.file.save(f"namuna-{part.pk}.wav", make_audio(base=180 + 40 * i), save=False)
            media.save()

    def add_homework(self, lesson, index):
        assignment = LessonAssignment.objects.create(
            lesson=lesson, levels="A2, B1, B2, C1", needs_review=True, instructions=demo.HOMEWORK_TEXT)
        i = (index + 3) % len(demo.SAMPLE_PROMPTS)
        part = AssignmentPart.objects.create(assignment=assignment, order=1, title="Nomzod javobi",
                                             instruction=demo.SAMPLE_PROMPTS[i], expert_level=demo.EXPERT_LEVELS[i])
        audio = PartMedia(part=part, kind="audio", order=1)
        audio.file.save(f"uy-vazifa-{part.pk}.wav", make_audio(base=200 + 30 * i), save=False)
        audio.save()
        card = PartMedia(part=part, kind="file", order=2)
        card.file.save(f"topshiriq-kartasi-{part.pk}.pdf",
                       make_pdf("Topshiriq kartasi", [demo.SAMPLE_PROMPTS[i], demo.HOMEWORK_TEXT]), save=False)
        card.save()

    def add_exam(self, module):
        exam = Exam.objects.create(module=module, question_count=10, time_limit_min=15)
        difficulties = [Difficulty.EASY, Difficulty.MEDIUM, Difficulty.MEDIUM, Difficulty.HARD]
        for q_order, (text, options) in enumerate(self.random.sample(demo.QUESTIONS, 12), start=1):
            question = ExamQuestion.objects.create(exam=exam, order=q_order, text=text,
                                                   difficulty=difficulties[q_order % 4])
            shuffled = list(enumerate(options))
            self.random.shuffle(shuffled)
            for o_order, (original, option_text) in enumerate(shuffled, start=1):
                ExamOption.objects.create(question=question, order=o_order, text=option_text,
                                          is_correct=original == 0)

    def add_final(self, course):
        """Yakuniy imtihon (10b): test (bankda 12, urinishda 10) + 5 namuna (audio, rasmiy baho)."""
        exam = Exam.objects.create(course=course, title="Yakuniy imtihon", has_test=True, has_samples=True,
                                   question_count=10, pass_score=70, sample_pass_score=60, time_limit_min=60,
                                   attempts=2, levels="A2, B1, B2, C1")
        for q_order, (text, options) in enumerate(demo.QUESTIONS, start=1):
            question = ExamQuestion.objects.create(exam=exam, order=q_order, text=text)
            for o_order, option_text in enumerate(options, start=1):
                ExamOption.objects.create(question=question, order=o_order, text=option_text, is_correct=o_order == 1)
        for n, (prompt, level) in enumerate(zip(demo.SAMPLE_PROMPTS, demo.EXPERT_LEVELS), start=1):
            sample = ExamSample.objects.create(exam=exam, order=n, title=f"Yakuniy namuna {n}", instruction=prompt,
                                               expert_level=level)
            media = SampleMedia(sample=sample, kind="audio", order=1)
            media.file.save(f"yakuniy-{sample.pk}.wav", make_audio(base=160 + 35 * n), save=False)
            media.save()
        return exam
