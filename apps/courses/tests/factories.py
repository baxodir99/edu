"""Kurs kontenti uchun to'qima ma'lumot."""
from ..models import (
    Course, CourseAccess, Lesson, LessonKind, Mentor, Module, Option, Question, Quiz,
    RatingSample, Requirement, Review, TranscriptBlock,
)


def make_course(title="Sinov kursi", published=True, access=CourseAccess.GROUP, **extra):
    mentor = Mentor.objects.create(name="Sinov Mentorov", position="Katta o'qituvchi", bio="To'qima.")
    course = Course.objects.create(
        title=title, category="Gapirish", access=access, mentor=mentor, hours=36,
        summary="Qisqa tavsif.", description="Birinchi xatboshi.\n\nIkkinchi\nxatboshi.",
        outcomes="Natija bir\n\nNatija ikki\n", topics="CEFR\nRubrika", is_published=published,
        intro_video_url="https://video.example.uz/intro.mp4", **extra,
    )
    Requirement.objects.create(course=course, text="Kompyuter", kind="equipment", order=2)
    Requirement.objects.create(course=course, text="Tajriba", kind="knowledge", order=1)

    first = Module.objects.create(course=course, title="Birinchi bo'lim", order=1)
    video = Lesson.objects.create(module=first, kind=LessonKind.VIDEO, title="Kirish", order=1,
                                  duration=600, video_url="https://video.example.uz/1.mp4")
    TranscriptBlock.objects.create(lesson=video, text="Maxfiy konspekt matni.")
    rating = Lesson.objects.create(module=first, kind=LessonKind.RATING, title="Baholash", order=2,
                                   duration=1200)
    RatingSample.objects.create(lesson=rating, title="Namuna 1", expert_level="B2")
    quiz = Quiz.objects.create(module=first)
    question = Question.objects.create(quiz=quiz, text="Savol?")
    Option.objects.create(question=question, text="To'g'ri", is_correct=True)
    Option.objects.create(question=question, text="Noto'g'ri")

    second = Module.objects.create(course=course, title="Ikkinchi bo'lim", order=2, duration_label="2 soat")
    Lesson.objects.create(module=second, kind=LessonKind.READING, title="O'qish", order=1, duration=900)

    Review.objects.create(course=course, author="Sinovchi A", rating=5, text="Yaxshi")
    Review.objects.create(course=course, author="Sinovchi B", rating=4, text="Yomon emas")
    Review.objects.create(course=course, author="Yashirin", rating=1, text="-", is_published=False)
    return course
