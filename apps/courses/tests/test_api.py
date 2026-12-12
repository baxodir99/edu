import json

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.common.tests.helpers import PASSWORD

from ..models import CourseAccess, Lesson, LessonKind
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
        self.assertEqual(card["lessonCount"], 3)
        self.assertEqual(card["rating"], 4.5)        # yashirin sharh hisobga olinmaydi
        self.assertEqual(card["reviewCount"], 2)
        self.assertEqual((card["certificate"], card["access"], card["students"]), (True, "group", 0))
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
        self.assertEqual(first["duration"], "30 daqiqa")
        self.assertEqual(second["duration"], "2 soat")
        self.assertIsNotNone(first["examId"])
        self.assertIsNone(second["examId"])
        self.assertEqual([(l["number"], l["kind"]) for l in first["lessons"]],
                         [("1.1", "video"), ("1.2", "rating")])
        self.assertEqual(second["lessons"][0]["number"], "2.1")

    def test_dars_mazmuni_va_javoblar_chiqmaydi(self):
        raw = json.dumps(self.client.get(f"/api/v1/courses/{self.course.id}").json())
        for secret in ("video.example.uz/1.mp4", "Maxfiy konspekt", "expertLevel", "B2",
                       "isCorrect", "To'g'ri"):
            self.assertNotIn(secret, raw)

    def test_topilmadi(self):
        draft = make_course(title="Qoralama", published=False)
        for course_id in (draft.id, "abc", "00000000-0000-0000-0000-000000000000"):
            res = self.client.get(f"/api/v1/courses/{course_id}")
            self.assertEqual((res.status_code, res.json()["code"]), (404, "not_found"))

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


class ContentRulesTests(TestCase):
    def setUp(self):
        self.module = make_course().modules.first()

    def lesson(self, **fields):
        return Lesson(module=self.module, title="X", **fields)

    def test_video_fayl_yoki_havola_va_uzunlik(self):
        with self.assertRaises(ValidationError) as err:
            self.lesson(kind=LessonKind.VIDEO).full_clean()
        self.assertEqual(set(err.exception.message_dict), {"video", "duration"})
        self.lesson(kind=LessonKind.VIDEO, video_url="https://v.example.uz/a.mp4", duration=60).full_clean()

    def test_muhokama_savoli_va_darajalar(self):
        with self.assertRaises(ValidationError):
            self.lesson(kind=LessonKind.DISCUSSION, prompt="  ").full_clean()
        with self.assertRaises(ValidationError):
            self.lesson(kind=LessonKind.RATING, levels="B1").full_clean()
        self.assertEqual(self.lesson(kind=LessonKind.RATING, levels="A2, B1,,C1").level_list,
                         ["A2", "B1", "C1"])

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
        lessons = list(module.lessons.all())
        quiz = module.quiz
        question = quiz.questions.first()
        urls = ["/admin/"]
        for name in ("course", "module", "lesson", "quiz", "question", "mentor", "review"):
            urls += [f"/admin/courses/{name}/", f"/admin/courses/{name}/add/"]
        urls += [
            f"/admin/courses/course/{self.course.pk}/change/",
            f"/admin/courses/module/{module.pk}/change/",
            f"/admin/courses/quiz/{quiz.pk}/change/",
            f"/admin/courses/question/{question.pk}/change/",
            f"/admin/courses/mentor/{self.course.mentor.pk}/change/",
        ] + [f"/admin/courses/lesson/{lesson.pk}/change/" for lesson in lessons]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def post_question(self, options):
        quiz = self.course.modules.first().quiz
        data = {"quiz": quiz.pk, "text": "Yangi savol", "order": 0,
                "options-TOTAL_FORMS": len(options), "options-INITIAL_FORMS": 0,
                "options-MIN_NUM_FORMS": 0, "options-MAX_NUM_FORMS": 1000}
        for index, (text, correct) in enumerate(options):
            data[f"options-{index}-text"] = text
            data[f"options-{index}-order"] = index
            if correct:
                data[f"options-{index}-is_correct"] = "on"
        return self.client.post("/admin/courses/question/add/", data)

    def test_savolda_bitta_togri_variant(self):
        self.assertEqual(self.post_question([("A", True), ("B", True)]).status_code, 200)
        self.assertEqual(self.post_question([("A", True)]).status_code, 200)
        self.assertEqual(self.post_question([("A", False), ("B", False)]).status_code, 200)
        self.assertEqual(self.post_question([("A", True), ("B", False)]).status_code, 302)

    def test_dars_turi_boyicha_maydonlar(self):
        video = Lesson.objects.get(kind=LessonKind.VIDEO)
        html = self.client.get(f"/admin/courses/lesson/{video.pk}/change/").content.decode()
        self.assertIn('name="video_url"', html)
        self.assertNotIn('name="prompt"', html)
        self.assertNotIn("samples-TOTAL_FORMS", html)
        rating = Lesson.objects.get(kind=LessonKind.RATING)
        html = self.client.get(f"/admin/courses/lesson/{rating.pk}/change/").content.decode()
        self.assertIn('name="levels"', html)
        self.assertIn("samples-TOTAL_FORMS", html)

    def test_mentor_akkaunti_faqat_mentor_rolidan(self):
        from apps.courses.models import Mentor
        field = Mentor._meta.get_field("user")
        self.assertEqual(field.get_limit_choices_to(), {"role": "mentor"})
