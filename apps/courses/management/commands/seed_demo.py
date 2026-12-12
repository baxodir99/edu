"""Ko'rish va sinash uchun namuna ma'lumot: 3 kurs (bo'limlar, 6 turdagi darslar, testlar, sharhlar),
guruhlar, to'qima nomzodlar va turli holatdagi arizalar.

    venv/Scripts/python.exe manage.py seed_demo            # bo'sh bazaga
    venv/Scripts/python.exe manage.py seed_demo --reset    # mavjud kurs kontentini o'chirib, qaytadan

Faqat DEBUG=True da ishlaydi (serverda tasodifan ishga tushmasin); kerak bo'lsa --force.
Rasmlar va audio shu yerda generatsiya qilinadi; videolar — Pexels'dagi ochiq kliplar.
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

from apps.accounts.models import Role, User
from apps.admissions import demo as admissions_demo
from apps.admissions.models import Application
from apps.courses.models import (
    Course, CourseAccess, Lesson, LessonKind, Mentor, Module, Option, Question, Quiz,
    RatingSample, Requirement, Review, TranscriptBlock,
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
            mentors = [self.make_mentor(data) for data in demo.MENTORS]
            courses = []
            courses.append(self.make_course(
                title="Gapirish (speaking) ko'nikmasini baholash",
                category="Gapirish", mentor=mentors[0], hours=36, order=1,
                summary="Multilevel imtihonida gapirish ko'nikmasini CEFR mezonlari, band descriptorlar va rubrikalar asosida xolis baholash.",
                modules=demo.SPEAKING_MODULES, video=demo.VIDEOS[0], colors=demo.MENTORS[0]["colors"],
            ))
            courses.append(self.make_course(
                title="Yozish (writing) ko'nikmasini baholash",
                category="Yozish", mentor=mentors[1], hours=36, order=2,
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
        self.stdout.write(self.style.SUCCESS(
            f"Tayyor: {Course.objects.count()} kurs, {Module.objects.count()} bo'lim, "
            f"{Lesson.objects.count()} dars, {Question.objects.count()} savol. "
            f"Mentor akkauntlari: {', '.join(m['phone'] for m in demo.MENTORS)} / {MENTOR_PASSWORD}\n"
            f"Guruhlar: {len(groups)}, arizalar: {Application.objects.count()}. "
            f"Nomzodlar: {candidates[0].phone}-{candidates[-1].phone} / {admissions_demo.CANDIDATE_PASSWORD}"
        ))

    def make_mentor(self, data):
        user, _ = User.objects.get_or_create(
            phone=data["phone"], defaults={"full_name": data["name"], "role": Role.MENTOR}
        )
        user.set_password(MENTOR_PASSWORD)
        user.save()
        mentor = Mentor.objects.create(user=user, name=data["name"], position=data["position"], bio=data["bio"])
        mentor.photo.save(f"mentor-{data['phone']}.png", make_avatar(data["name"], data["colors"]))
        return mentor

    def make_course(self, *, title, category, mentor, hours, order, summary, modules, video, colors,
                    access=CourseAccess.GROUP):
        paid = access == CourseAccess.GROUP
        course = Course.objects.create(
            title=title, category=category, access=access, mentor=mentor, hours=hours, order=order,
            summary=summary, intro_video_url=video, is_published=True,
            description="\n\n".join([
                f"Kurs {category.lower()} yo'nalishida baholovchilar malakasini oshirishga qaratilgan. "
                "Unda zamonaviy baholash yondashuvlari va xalqaro tajriba o'rganiladi.",
                "Tinglovchilar CEFR standartlari, band descriptorlar, baholovchilar o'rtasidagi ishonchlilik "
                "va kalibrlash jarayonlari bilan amalda tanishadilar.",
                "Kurs nazariy darslar, real javoblar asosidagi baholash mashqlari, muhokamalar va "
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
        order = 0

        def lesson(kind, lesson_title, duration, **fields):
            nonlocal order
            order += 1
            item = Lesson.objects.create(module=module, order=order, kind=kind, title=lesson_title,
                                         duration=duration, **fields)
            self.add_blocks(item)
            return item

        for title_ in video_titles:
            lesson(LessonKind.VIDEO, title_, self.random.choice([480, 610, 765, 840, 910]), video_url=video)
        lesson(LessonKind.READING, f"O'qish materiali: {title.lower()}", 15 * 60)
        if paid:
            rating = lesson(LessonKind.RATING, "Namunalarni baholash", 20 * 60, levels="A2, B1, B2, C1")
            self.add_samples(rating, 2, index, expert=True)
        lesson(LessonKind.DISCUSSION, "Muhokama", 10 * 60,
               prompt=demo.DISCUSSION_PROMPTS[index % len(demo.DISCUSSION_PROMPTS)])
        if paid:
            homework = lesson(LessonKind.HOMEWORK, "Uyga vazifa: bahoni asoslash", 30 * 60)
            self.add_samples(homework, 1, index + 3, expert=False)
            lesson(LessonKind.LIVE, "Jonli mashg'ulot: savol-javob", 90 * 60, live_minutes=90, platform="Zoom")

        quiz = Quiz.objects.create(module=module, question_count=10, time_limit=15)
        for q_order, (text, options) in enumerate(self.random.sample(demo.QUESTIONS, 12), start=1):
            question = Question.objects.create(quiz=quiz, order=q_order, text=text)
            shuffled = list(enumerate(options))
            self.random.shuffle(shuffled)
            for o_order, (original, option_text) in enumerate(shuffled, start=1):
                Option.objects.create(question=question, order=o_order, text=option_text,
                                      is_correct=original == 0)

    def add_blocks(self, lesson):
        if lesson.kind == LessonKind.HOMEWORK:
            TranscriptBlock.objects.create(lesson=lesson, order=1, text=demo.HOMEWORK_TEXT)
            return
        if lesson.kind == LessonKind.LIVE:
            TranscriptBlock.objects.create(
                lesson=lesson, order=1,
                text="Mentor bilan onlayn uchrashuv: bo'lim bo'yicha savollaringizga javob, chegaraviy namunalarni birgalikda tahlil qilish.")
            return
        for order, text in enumerate(demo.PARAGRAPHS, start=1):
            TranscriptBlock.objects.create(lesson=lesson, order=order * 2, text=text.format(title=lesson.title))
        title, text = self.random.choice(demo.CALLOUTS)
        TranscriptBlock.objects.create(lesson=lesson, order=3, kind="callout", title=title, text=text)

    def add_samples(self, lesson, count, offset, expert):
        for n in range(count):
            i = (offset + n) % len(demo.SAMPLE_PROMPTS)
            sample = RatingSample.objects.create(
                lesson=lesson, order=n + 1, title=f"Namuna {n + 1}", prompt=demo.SAMPLE_PROMPTS[i],
                expert_level=demo.EXPERT_LEVELS[i] if expert else "",
            )
            sample.audio.save(f"sample-{lesson.pk}-{n + 1}.wav", make_audio(base=180 + 40 * i))
