import json

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.common.tests.helpers import PASSWORD

from django.core.files.uploadedfile import SimpleUploadedFile

from ..models import (
    AssignmentPart, CourseAccess, Lesson, LessonAssignment, LessonPdf, LessonQuiz, LessonText,
    LessonType, LessonVideo, PartMedia, QuizQuestion,
)
from ..services.catalog import format_minutes
from .factories import make_course


class CatalogTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.course = make_course()

    def test_royxat_faqat_chop_etilganlar(self):
        make_course(title="Qoralama", published=False)
        body = self.client.get("/api/v1/courses").json()
        self.assertEqual([c["title"] for c in body], ["Sinov kursi"])

    def test_royxat_kartasi(self):
        card = self.client.get("/api/v1/courses").json()[0]
        self.assertEqual(card["mentor"], {"name": "Sinov Mentorov", "role": "Katta o'qituvchi",
                                          "bio": "To'qima.", "photo": None})
        self.assertEqual(card["lessonCount"], 4)
        self.assertEqual(card["rating"], 4.5)        # yashirin sharh hisobga olinmaydi
        self.assertEqual(card["reviewCount"], 2)
        self.assertEqual((card["certificate"], card["access"], card["students"]), (True, "group", 0))
        self.assertEqual(card["price"], 1_500_000)
        self.assertIsNone(card["cover"])
        self.assertNotIn("curriculum", card)

    def test_filtrlar(self):
        make_course(title="Tekin", access=CourseAccess.OPEN)
        open_ = self.client.get("/api/v1/courses?access=open").json()
        self.assertEqual([c["title"] for c in open_], ["Tekin"])
        self.assertFalse(open_[0]["certificate"])
        self.assertEqual(self.client.get("/api/v1/courses?category=Yozish").json(), [])
        self.assertEqual(len(self.client.get("/api/v1/courses?access=xato").json()), 2)

    def test_kurs_sahifasi(self):
        body = self.client.get(f"/api/v1/courses/{self.course.id}").json()
        self.assertEqual(body["description"], ["Birinchi xatboshi.", "Ikkinchi xatboshi."])
        self.assertEqual(body["outcomes"], ["Natija bir", "Natija ikki"])
        self.assertEqual(body["topics"], ["CEFR", "Rubrika"])
        self.assertEqual([r["text"] for r in body["requirements"]], ["Tajriba", "Kompyuter"])
        self.assertEqual(body["videoUrl"], "https://video.example.uz/intro.mp4")
        self.assertEqual({r["author"] for r in body["reviews"]}, {"Sinovchi A", "Sinovchi B"})
        self.assertRegex(body["reviews"][0]["date"], r"^\d{4}-\d{2}-\d{2}$")

        first, second = body["curriculum"]
        self.assertEqual(first["duration"], "35 daqiqa")
        self.assertEqual(second["duration"], "2 soat")
        self.assertIsNotNone(first["examId"])
        self.assertIsNone(second["examId"])
        self.assertEqual([(l["number"], l["type"], l["durationMin"]) for l in first["lessons"]],
                         [("1.1", "zoom_video", 10), ("1.2", "task", 20), ("1.3", "quiz", 5)])
        self.assertEqual(set(first["lessons"][0]), {"id", "number", "type", "title", "durationMin"})
        self.assertEqual(second["lessons"][0]["number"], "2.1")

    def test_dars_mazmuni_va_javoblar_chiqmaydi(self):
        raw = json.dumps(self.client.get(f"/api/v1/courses/{self.course.id}").json())
        for secret in ("video.example.uz/1.mp4", "Maxfiy matn", "expertLevel", "B2",
                       "isCorrect", "To'g'ri", "Kichik savol"):
            self.assertNotIn(secret, raw)

    def test_topilmadi(self):
        draft = make_course(title="Qoralama", published=False)
        for course_id in (draft.id, "abc", "00000000-0000-0000-0000-000000000000"):
            res = self.client.get(f"/api/v1/courses/{course_id}")
            self.assertEqual((res.status_code, res.json()["error"]["code"]), (404, "NOT_FOUND"))

    def test_eskirgan_token_bilan_ham_ochiladi(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer eskirgan")
        self.assertEqual(self.client.get("/api/v1/courses").status_code, 200)

    def test_sorovlar_soni_kurslar_soniga_bogliq_emas(self):
        for index in range(3):
            make_course(title=f"Kurs {index}")
        with self.assertNumQueries(1):
            self.client.get("/api/v1/courses")
        with self.assertNumQueries(5):
            self.client.get(f"/api/v1/courses/{self.course.id}")


def tiny_pdf(pages=2):
    """Sinov uchun haqiqiy PDF (Pillow bilan)."""
    import io

    from PIL import Image

    buffer = io.BytesIO()
    images = [Image.new("RGB", (60, 80), "white") for _ in range(pages)]
    images[0].save(buffer, format="PDF", save_all=True, append_images=images[1:])
    return SimpleUploadedFile("dars.pdf", buffer.getvalue(), content_type="application/pdf")


class ContentRulesTests(TestCase):
    def setUp(self):
        self.course = make_course()
        self.module = self.course.modules.first()

    def lesson(self, type_):
        return Lesson.objects.create(module=self.module, title="X", type=type_)

    def test_video_fayl_yoki_havola(self):
        lesson = self.lesson(LessonType.ZOOM_VIDEO)
        with self.assertRaises(ValidationError) as err:
            LessonVideo(lesson=lesson, source="upload", duration_sec=60).full_clean()
        self.assertIn("file", err.exception.message_dict)
        with self.assertRaises(ValidationError) as err:
            LessonVideo(lesson=lesson, source="url", duration_sec=60).full_clean()
        self.assertIn("url", err.exception.message_dict)
        with self.assertRaises(ValidationError) as err:
            LessonVideo(lesson=lesson, source="url", url="https://v.example.uz/a.mp4", duration_sec=0).full_clean()
        self.assertIn("duration_sec", err.exception.message_dict)
        LessonVideo(lesson=lesson, source="url", url="https://v.example.uz/a.mp4", duration_sec=60).full_clean()

    def test_matn_tozalanadi(self):
        text = LessonText.objects.create(
            lesson=self.lesson(LessonType.TEXT), read_min=5,
            body_html='<p onclick="x()">Salom<script>alert(1)</script> <a href="https://a.uz">havola</a></p>')
        self.assertNotIn("script", text.body_html)
        self.assertNotIn("onclick", text.body_html)
        self.assertIn("Salom", text.body_html)
        self.assertIn('rel="noopener noreferrer"', text.body_html)

    def test_pdf_sahifalari_sanaladi(self):
        pdf = LessonPdf(lesson=self.lesson(LessonType.PDF), file=tiny_pdf(3))
        pdf.full_clean()
        self.assertEqual(pdf.page_count, 3)
        broken = LessonPdf(lesson=self.lesson(LessonType.PDF),
                           file=SimpleUploadedFile("b.pdf", b"bu pdf emas", content_type="application/pdf"))
        with self.assertRaises(ValidationError) as err:
            broken.full_clean()
        self.assertIn("file", err.exception.message_dict)

    def test_topshiriq_darajalari_va_ekspert_bahosi(self):
        assignment = LessonAssignment(lesson=self.lesson(LessonType.TASK), levels="B1")
        with self.assertRaises(ValidationError):
            assignment.full_clean()
        assignment.levels = "A2, B1,,C1"
        assignment.save()
        self.assertEqual(assignment.level_list, ["A2", "B1", "C1"])
        with self.assertRaises(ValidationError):
            AssignmentPart(assignment=assignment, title="Q", expert_level="B2").full_clean()
        AssignmentPart(assignment=assignment, title="Q", expert_level="C1").full_clean()

    def test_qism_fayli_turi_tekshiriladi(self):
        part = AssignmentPart.objects.create(assignment=LessonAssignment.objects.create(
            lesson=self.lesson(LessonType.TASK)), title="Q")
        bad = PartMedia(part=part, kind="audio", file=SimpleUploadedFile("a.pdf", b"x"))
        with self.assertRaises(ValidationError):
            bad.full_clean()
        PartMedia(part=part, kind="file", file=SimpleUploadedFile("a.pdf", b"x")).full_clean()

    def test_qisqa_javob_kaliti_shart(self):
        quiz = LessonQuiz.objects.create(lesson=self.lesson(LessonType.QUIZ))
        with self.assertRaises(ValidationError):
            QuizQuestion(quiz=quiz, kind="short", text="?", answer_text=" ").full_clean()

    def test_material_xossasi(self):
        empty = self.lesson(LessonType.SLIDES)
        self.assertIsNone(empty.material)
        video = self.module.lessons.get(type=LessonType.ZOOM_VIDEO)
        self.assertEqual(video.material.duration_sec, 600)

    def test_davomiylik_matni(self):
        self.assertEqual([format_minutes(s) for s in (0, 1800, 3600, 4500)],
                         ["0 daqiqa", "30 daqiqa", "1 soat", "1 soat 15 daqiqa"])


class AdminTests(TestCase):
    def setUp(self):
        self.course = make_course()
        self.admin = User.objects.create_superuser(phone="998930000001", password=PASSWORD)
        self.client.force_login(self.admin)

    def test_sahifalar_ochiladi(self):
        module = self.course.modules.first()
        exam = module.exam
        quiz = LessonQuiz.objects.first()
        part = AssignmentPart.objects.first()
        for type_ in (LessonType.PDF, LessonType.SLIDES, LessonType.ZOOM):
            Lesson.objects.create(module=module, title=type_, type=type_)
        urls = ["/admin/"]
        for name in ("course", "module", "lesson", "exam", "examquestion", "quizquestion",
                     "assignmentpart", "mentor", "review"):
            urls += [f"/admin/courses/{name}/", f"/admin/courses/{name}/add/"]
        urls += ["/admin/courses/lessonquiz/", "/admin/courses/lessonassignment/"]
        urls += [
            f"/admin/courses/course/{self.course.pk}/change/",
            f"/admin/courses/module/{module.pk}/change/",
            f"/admin/courses/exam/{exam.pk}/change/",
            f"/admin/courses/examquestion/{exam.bank.first().pk}/change/",
            f"/admin/courses/lessonquiz/{quiz.pk}/change/",
            f"/admin/courses/quizquestion/{quiz.questions.first().pk}/change/",
            f"/admin/courses/lessonassignment/{part.assignment.pk}/change/",
            f"/admin/courses/assignmentpart/{part.pk}/change/",
            f"/admin/courses/mentor/{self.course.mentor.pk}/change/",
        ] + [f"/admin/courses/lesson/{lesson.pk}/change/" for lesson in Lesson.objects.all()]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def formset(self, prefix, rows, extra_fields=()):
        data = {f"{prefix}-TOTAL_FORMS": len(rows), f"{prefix}-INITIAL_FORMS": 0,
                f"{prefix}-MIN_NUM_FORMS": 0, f"{prefix}-MAX_NUM_FORMS": 1000}
        for index, row in enumerate(rows):
            text, correct = row[0], row[1]
            data[f"{prefix}-{index}-text"] = text
            data[f"{prefix}-{index}-order"] = index
            if correct:
                data[f"{prefix}-{index}-is_correct"] = "on"
            if len(row) > 2:
                data[f"{prefix}-{index}-match_key"] = row[2]
        return data

    def post_exam_question(self, options):
        data = {"exam": self.course.modules.first().exam.pk, "text": "Yangi savol", "order": 0,
                "difficulty": "medium", "active": "on", **self.formset("options", options)}
        return self.client.post("/admin/courses/examquestion/add/", data)

    def test_bank_savolida_bitta_togri_variant(self):
        self.assertEqual(self.post_exam_question([("A", True), ("B", True)]).status_code, 200)
        self.assertEqual(self.post_exam_question([("A", True)]).status_code, 200)
        self.assertEqual(self.post_exam_question([("A", False), ("B", False)]).status_code, 200)
        self.assertEqual(self.post_exam_question([("A", True), ("B", False)]).status_code, 302)

    def post_quiz_question(self, kind, options, answer_text=""):
        data = {"quiz": LessonQuiz.objects.first().pk, "kind": kind, "text": "Savol", "order": 0,
                "answer_text": answer_text, "explain": "", **self.formset("options", options)}
        return self.client.post("/admin/courses/quizquestion/add/", data)

    def test_kichik_test_savol_turlari(self):
        cases = [
            ("single", [("A", True), ("B", True)], "", 200),
            ("single", [("A", True), ("B", False)], "", 302),
            ("multi", [("A", False), ("B", False)], "", 200),
            ("multi", [("A", True), ("B", True), ("C", False)], "", 302),
            ("match", [("A", False, "1"), ("B", False, "")], "", 200),
            ("match", [("A", False, "1"), ("B", False, "2")], "", 302),
            ("short", [("A", True)], "javob", 200),
            ("short", [], "", 200),
            ("short", [], "Javob", 302),
        ]
        for kind, options, answer, expected in cases:
            with self.subTest(kind=kind, options=options):
                self.assertEqual(self.post_quiz_question(kind, options, answer).status_code, expected)

    def test_dars_turi_boyicha_material(self):
        video = Lesson.objects.get(type=LessonType.ZOOM_VIDEO)
        html = self.client.get(f"/admin/courses/lesson/{video.pk}/change/").content.decode()
        self.assertIn('name="video-0-duration_sec"', html)
        self.assertNotIn("body_html", html)
        text = Lesson.objects.get(type=LessonType.TEXT)
        html = self.client.get(f"/admin/courses/lesson/{text.pk}/change/").content.decode()
        self.assertIn("body_html", html)
        self.assertNotIn("duration_sec", html)

    def test_dars_turi_ozgarmaydi(self):
        video = Lesson.objects.get(type=LessonType.ZOOM_VIDEO)
        html = self.client.get(f"/admin/courses/lesson/{video.pk}/change/").content.decode()
        self.assertNotIn('name="type"', html)

    def test_mentor_akkaunti_faqat_mentor_rolidan(self):
        from apps.courses.models import Mentor
        field = Mentor._meta.get_field("user")
        self.assertEqual(field.get_limit_choices_to(), {"role": "mentor"})
