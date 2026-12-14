"""Kurs kontenti uchun to'qima ma'lumot."""
from ..models import (
    AssignmentPart, Course, CourseAccess, Exam, ExamOption, ExamQuestion, Lesson, LessonAssignment,
    LessonQuiz, LessonText, LessonType, LessonVideo, Mentor, Module, QuizOption, QuizQuestion,
    Requirement, Review,
)


def make_course(title="Sinov kursi", published=True, access=CourseAccess.GROUP, price=None, **extra):
    mentor = Mentor.objects.create(name="Sinov Mentorov", position="Katta o'qituvchi", bio="To'qima.")
    if price is None:
        price = 1_500_000 if access == CourseAccess.GROUP else 0
    course = Course.objects.create(
        title=title, category="Gapirish", access=access, price=price, mentor=mentor, hours=36,
        summary="Qisqa tavsif.", description="Birinchi xatboshi.\n\nIkkinchi\nxatboshi.",
        outcomes="Natija bir\n\nNatija ikki\n", topics="CEFR\nRubrika", is_published=published,
        intro_video_url="https://video.example.uz/intro.mp4", **extra,
    )
    Requirement.objects.create(course=course, text="Kompyuter", kind="equipment", order=2)
    Requirement.objects.create(course=course, text="Tajriba", kind="knowledge", order=1)

    first = Module.objects.create(course=course, title="Birinchi bo'lim", order=1)
    video = Lesson.objects.create(module=first, type=LessonType.ZOOM_VIDEO, title="Kirish", order=1,
                                  duration_min=10)
    LessonVideo.objects.create(lesson=video, source="url", url="https://video.example.uz/1.mp4", duration_sec=600)
    task = Lesson.objects.create(module=first, type=LessonType.TASK, title="Baholash", order=2, duration_min=20)
    assignment = LessonAssignment.objects.create(lesson=task)
    AssignmentPart.objects.create(assignment=assignment, title="Namuna 1", expert_level="B2")
    check = Lesson.objects.create(module=first, type=LessonType.QUIZ, title="Tekshiruv", order=3, duration_min=5)
    quiz = LessonQuiz.objects.create(lesson=check)
    quiz_question = QuizQuestion.objects.create(quiz=quiz, text="Kichik savol?")
    QuizOption.objects.create(question=quiz_question, text="Ha", is_correct=True)
    QuizOption.objects.create(question=quiz_question, text="Yo'q")
    exam = Exam.objects.create(module=first)
    question = ExamQuestion.objects.create(exam=exam, text="Savol?")
    ExamOption.objects.create(question=question, text="To'g'ri", is_correct=True)
    ExamOption.objects.create(question=question, text="Noto'g'ri")

    second = Module.objects.create(course=course, title="Ikkinchi bo'lim", order=2, duration_label="2 soat")
    reading = Lesson.objects.create(module=second, type=LessonType.TEXT, title="O'qish", order=1, duration_min=15)
    LessonText.objects.create(lesson=reading, body_html="<p>Maxfiy matn</p>", read_min=15)

    Review.objects.create(course=course, author="Sinovchi A", rating=5, text="Yaxshi")
    Review.objects.create(course=course, author="Sinovchi B", rating=4, text="Yomon emas")
    Review.objects.create(course=course, author="Yashirin", rating=1, text="-", is_published=False)
    return course
