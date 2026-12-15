"""Admin API 9c: kurslar, bo'limlar, darslar, material, kichik test, topshiriq, bo'lim testi, fayl yuklash.

Asosiy qoida: talaba ishlatgan narsani buzadigan amal → 409 CONTENT_IN_USE.
"""
import io
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import CacheClearMixin, make_candidate, make_mentor, make_staff
from apps.courses.models import (
    AssignmentPart, Course, ExamQuestion, Lesson, LessonType, Mentor, Module, QuizOption, QuizQuestion,
)
from apps.courses.tests.factories import make_course
from apps.learning.models import (
    Enrollment, ExamAnswer, ExamAttempt, LessonProgress, TaskAnswer, TaskSubmission,
)
from apps.staff.models import AuditLog
from apps.uploads.models import Media
from apps.uploads.services import files

from .test_auth import API, admin_client


def png(name="rasm.png", size=(4, 3)):
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def pdf(name="qollanma.pdf", pages=2):
    from pypdf import PdfWriter

    writer, buffer = PdfWriter(), io.BytesIO()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    writer.write(buffer)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="application/pdf")


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.course = make_course()
        self.first, self.second = self.course.modules.order_by("order")
        self.editor = make_staff(phone="998935550010", role="Kontent menejeri")
        self.as_editor = admin_client(self.editor)
        self.as_super = admin_client(make_staff(phone="998935559999"))

    def upload(self, file, kind, client=None):
        res = (client or self.as_editor).post(f"{API}/uploads", {"file": file, "kind": kind}, format="multipart")
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()

    def enroll(self):
        group = make_group(self.course, starts_on=timezone.localdate() - timedelta(days=2))
        n = Enrollment.objects.count() + 1
        candidate = make_candidate(f"99890111{n:04d}", f"3010190000{n:04d}")
        return Enrollment.objects.create(user=candidate, course=self.course, group=group)


class PermissionTests(Base):
    def test_mentor_va_moliyachi_kontentga_kirmaydi(self):
        group = make_group(self.course)
        for client in (admin_client(make_mentor(groups=[group])),
                       admin_client(make_staff(phone="998935550011", role="Moliyachi"))):
            self.assertEqual(client.get(f"{API}/courses").status_code, 403)
            self.assertEqual(client.get(f"{API}/lessons/{Lesson.objects.first().pk}").status_code, 403)
            res = client.post(f"{API}/uploads", {"file": png(), "kind": "image"}, format="multipart")
            self.assertEqual(res.status_code, 403)
        self.assertEqual(self.as_editor.get(f"{API}/courses").status_code, 200)


class CourseTests(Base):
    def test_royxat_yaratish_nashr(self):
        cover = self.upload(png(), "image")
        mentor = Mentor.objects.get()
        res = self.as_editor.post(f"{API}/courses", {
            "title": "Tinglash", "category": "Tinglash", "mentorId": str(mentor.pk), "summary": "Qisqa",
            "price": 900_000, "outcomes": ["Bir", " ", "Ikki"], "requirements": [{"text": "Quloqchin",
                                                                                  "kind": "equipment"}],
            "coverMediaId": cover["id"],
        }, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["published"], body["outcomes"], body["requirements"][0]["kind"]),
                         (False, ["Bir", "Ikki"], "equipment"))
        self.assertTrue(body["cover"].endswith(".png"))
        self.assertTrue(Media.objects.get().attached)
        self.assertEqual([i["code"] for i in body["issues"]], ["no_lessons"])

        listing = self.as_editor.get(f"{API}/courses?status=draft").json()
        self.assertEqual((listing["counts"], listing["total"]), ({"all": 2, "published": 1, "draft": 1}, 1))
        self.assertEqual(listing["categories"], ["Gapirish", "Tinglash"])

        res = self.as_editor.post(f"{API}/courses/{body['id']}/publish")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (422, "NOT_READY"))
        self.assertEqual(res.json()["error"]["details"]["issues"][0]["code"], "no_lessons")
        res = self.as_editor.delete(f"{API}/courses/{self.course.pk}/publish")
        self.assertFalse(res.json()["published"])
        self.assertTrue(self.as_editor.post(f"{API}/courses/{self.course.pk}/publish").json()["published"])

        res = self.as_editor.patch(f"{API}/courses/{body['id']}", {"price": 1_000_000, "coverMediaId": None},
                                   format="json")
        self.assertEqual((res.json()["price"], res.json()["cover"]), (1_000_000, None))
        self.assertEqual(self.as_editor.patch(f"{API}/courses/{body['id']}", {"mentorId": str(self.course.pk)},
                                              format="json").status_code, 400)
        self.assertTrue(AuditLog.objects.filter(action="course.create").exists())

    def test_tafsilot_va_ochirish(self):
        body = self.as_editor.get(f"{API}/courses/{self.course.pk}").json()
        tree = body["modulesTree"]
        self.assertEqual([len(m["lessons"]) for m in tree], [3, 1])
        self.assertEqual(tree[0]["exam"]["bankActive"], 1)
        self.assertIn("small_bank", [i["code"] for i in body["issues"]])
        make_group(self.course)
        res = self.as_editor.delete(f"{API}/courses/{self.course.pk}")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "CONTENT_IN_USE"))
        empty = Course.objects.create(title="Bo'sh", category="X", mentor=Mentor.objects.get(), summary="-")
        self.assertEqual(self.as_editor.delete(f"{API}/courses/{empty.pk}").status_code, 204)
        self.assertEqual(self.as_editor.get(f"{API}/mentors").json()["items"][0]["courses"], 1)


class UploadTests(Base):
    def test_turlar_va_tekshiruv(self):
        body = self.upload(pdf(pages=3), "pdf")
        self.assertEqual((body["pageCount"], body["fileName"]), (3, "qollanma.pdf"))
        self.assertEqual((self.upload(png(size=(8, 5)), "image")["width"]), 8)
        bad = [({"file": SimpleUploadedFile("x.exe", b"MZ"), "kind": "file"}, "file"),
               ({"file": SimpleUploadedFile("x.pdf", b"bu pdf emas"), "kind": "pdf"}, "file"),
               ({"file": SimpleUploadedFile("x.png", b"rasm emas"), "kind": "image"}, "file"),
               ({"file": png(), "kind": "boshqa"}, "kind")]
        for data, field in bad:
            res = self.as_editor.post(f"{API}/uploads", data, format="multipart")
            self.assertEqual(res.status_code, 400, data)
            self.assertIn(field, res.json()["error"]["details"]["fields"])

    def test_yetim_fayllar_tozalanadi(self):
        old = files.store(png(), "image", self.editor)
        Media.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
        fresh = files.store(png(), "image", self.editor)
        call_command("cleanup_uploads", stdout=io.StringIO())
        self.assertEqual(list(Media.objects.values_list("pk", flat=True)), [fresh.pk])


class StructureTests(Base):
    def test_bolim_qoshish_tartib_ochirish(self):
        res = self.as_editor.post(f"{API}/courses/{self.course.pk}/modules", {"title": "Uchinchi"}, format="json")
        third = res.json()
        self.assertEqual((res.status_code, third["order"]), (201, 3))
        ids = [third["id"], str(self.second.pk), str(self.first.pk)]
        items = self.as_editor.put(f"{API}/courses/{self.course.pk}/modules/order", {"ids": ids},
                                   format="json").json()["items"]
        self.assertEqual([i["id"] for i in items], ids)
        res = self.as_editor.put(f"{API}/courses/{self.course.pk}/modules/order", {"ids": ids[:2]}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.as_editor.patch(f"{API}/modules/{third['id']}", {"durationLabel": "1 soat"},
                                              format="json").json()["durationLabel"], "1 soat")
        self.assertEqual(self.as_editor.delete(f"{API}/modules/{third['id']}").status_code, 204)

        enrollment = self.enroll()
        LessonProgress.objects.create(enrollment=enrollment, lesson=self.first.lessons.first(),
                                      opened_at=timezone.now())
        res = self.as_editor.delete(f"{API}/modules/{self.first.pk}")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error"]["details"]["usage"], {"progress": 1})
        self.assertTrue(Module.objects.filter(pk=self.first.pk).exists())

    def test_dars_yaratish_turini_ozgartirish_kochirish(self):
        res = self.as_editor.post(f"{API}/modules/{self.second.pk}/lessons",
                                  {"title": "Yangi", "type": "text", "durationMin": 12}, format="json")
        lesson = res.json()
        self.assertEqual((res.status_code, lesson["order"], lesson["material"]), (201, 2, None))
        url = f"{API}/lessons/{lesson['id']}"
        self.as_editor.put(f"{url}/material", {"bodyHtml": "<p>Salom</p><script>x()</script>"}, format="json")
        body = self.as_editor.get(url).json()
        self.assertEqual(body["material"]["bodyHtml"], "<p>Salom</p>")
        body = self.as_editor.patch(url, {"type": "zoom"}, format="json").json()
        self.assertEqual((body["materialReset"], body["type"], body["material"]), (True, "zoom", None))
        self.assertEqual(Lesson.objects.get(pk=lesson["id"]).live_sessions.count(), 0)   # guruh yo'q
        body = self.as_editor.patch(url, {"moduleId": str(self.first.pk)}, format="json").json()
        self.assertEqual((body["moduleId"], body["order"]), (str(self.first.pk), 4))
        other = Course.objects.create(title="Boshqa", category="X", mentor=Mentor.objects.get(), summary="-")
        alien = Module.objects.create(course=other, title="Begona")
        self.assertEqual(self.as_editor.patch(url, {"moduleId": str(alien.pk)}, format="json").status_code, 400)
        ids = [str(pk) for pk in self.first.lessons.order_by("-order").values_list("pk", flat=True)]
        self.as_editor.put(f"{API}/modules/{self.first.pk}/lessons/order", {"ids": ids}, format="json")
        self.assertEqual(str(self.first.lessons.order_by("order").first().pk), ids[0])

    def test_ishlatilgan_dars_himoyalangan(self):
        lesson = self.second.lessons.get()
        LessonProgress.objects.create(enrollment=self.enroll(), lesson=lesson, read_at=timezone.now())
        url = f"{API}/lessons/{lesson.pk}"
        self.assertEqual(self.as_editor.get(url).json()["usage"], {"progress": 1})
        self.assertEqual(self.as_editor.patch(url, {"type": "pdf"}, format="json").status_code, 409)
        self.assertEqual(self.as_editor.delete(url).status_code, 409)
        res = self.as_editor.patch(url, {"title": "Yangi nom"}, format="json")        # nom — mumkin
        self.assertEqual(res.json()["title"], "Yangi nom")


class MaterialTests(Base):
    def lesson(self, kind):
        return Lesson.objects.create(module=self.second, type=kind, title=kind, order=9)

    def put(self, lesson, data, part="material"):
        return self.as_editor.put(f"{API}/lessons/{lesson.pk}/{part}", data, format="json")

    def test_pdf_slaydlar_jonli_video(self):
        lesson = self.lesson(LessonType.PDF)
        self.assertEqual(self.put(lesson, {"downloadable": True}).status_code, 400)       # fayl yo'q
        media = self.upload(pdf(), "pdf")
        body = self.put(lesson, {"mediaId": media["id"], "downloadable": True}).json()["material"]
        self.assertEqual((body["pageCount"], body["downloadable"]), (2, True))
        image = self.upload(png(), "image")
        self.assertEqual(self.put(lesson, {"mediaId": image["id"]}).status_code, 400)    # turi boshqa

        slides = self.lesson(LessonType.SLIDES)
        one, two = self.upload(png(), "image"), self.upload(png(), "image")
        body = self.put(slides, {"slides": [{"mediaId": one["id"], "note": "Bir"},
                                            {"mediaId": two["id"]}]}).json()["material"]["slides"]
        self.assertEqual([s["note"] for s in body], ["Bir", ""])
        body = self.put(slides, {"slides": [{"id": body[1]["id"], "note": "Endi birinchi"}]}).json()
        self.assertEqual([s["note"] for s in body["material"]["slides"]], ["Endi birinchi"])
        self.assertEqual(self.put(slides, {"slides": [{"note": "rasmsiz"}]}).status_code, 400)

        zoom = self.lesson(LessonType.ZOOM)
        self.assertEqual(self.put(zoom, {"durationMin": 60, "agenda": "Reja"}).json()["material"]["durationMin"],
                         60)

        video = self.lesson(LessonType.ZOOM_VIDEO)
        self.assertEqual(self.put(video, {"source": "url", "url": "https://v.example.uz/a.mp4"}).status_code, 400)
        body = self.put(video, {"source": "url", "url": "https://v.example.uz/a.mp4", "durationSec": 300,
                                "posterMediaId": image["id"]}).json()["material"]
        self.assertEqual((body["durationSec"], body["minWatchPct"], body["poster"] is not None), (300, 95, True))
        res = self.put(video, {"source": "upload"})
        self.assertEqual(res.status_code, 400)                                            # fayl yo'q
        clip = self.upload(SimpleUploadedFile("dars.mp4", b"0" * 64), "video")
        body = self.put(video, {"source": "upload", "mediaId": clip["id"]}).json()["material"]
        self.assertEqual((body["source"], body["url"], body["file"].endswith(".mp4")), ("upload", "", True))
        quiz = {"questions": [{"kind": "short", "text": "?", "answerText": "!"}]}
        self.assertEqual(self.put(lesson, quiz, part="quiz").json()["error"]["code"], "WRONG_TYPE")

    def test_kichik_test(self):
        lesson = Lesson.objects.get(type=LessonType.QUIZ)
        question = QuizQuestion.objects.get()
        url = f"{API}/lessons/{lesson.pk}/quiz"
        bad = {"questions": [{"kind": "single", "text": "S", "options": [
            {"text": "A", "isCorrect": True}, {"text": "B", "isCorrect": True}]}]}
        self.assertEqual(self.as_editor.put(url, bad, format="json").status_code, 400)
        res = self.as_editor.put(url, {"passScore": 80, "questions": [
            {"id": str(question.pk), "kind": "single", "text": "Yangilangan?", "options": [
                {"id": str(question.options.get(is_correct=True).pk), "text": "Ha", "isCorrect": True},
                {"text": "Balki"}]},
            {"kind": "short", "text": "Poytaxt?", "answerText": "Toshkent"},
            {"kind": "match", "text": "Moslang", "options": [{"text": "A", "matchKey": "1"},
                                                             {"text": "B", "matchKey": "2"}]},
        ]}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        material = res.json()["material"]
        self.assertEqual((material["passScore"], len(material["questions"])), (80, 3))
        self.assertEqual(material["questions"][0]["id"], str(question.pk))                # id saqlanadi
        self.assertTrue(material["questions"][0]["options"][0]["isCorrect"])
        self.assertEqual(QuizOption.objects.filter(question=question).count(), 2)

    def test_topshiriq(self):
        lesson = Lesson.objects.get(type=LessonType.TASK)
        part = AssignmentPart.objects.get()
        url = f"{API}/lessons/{lesson.pk}/assignment"
        audio = self.upload(SimpleUploadedFile("namuna.mp3", b"ID3" + b"0" * 100), "audio")
        res = self.as_editor.put(url, {"levels": ["B1", "B2", "C1"], "parts": [
            {"id": str(part.pk), "title": "Namuna 1", "expertLevel": "C1", "media": [{"mediaId": audio["id"]}]},
            {"title": "Namuna 2", "expertLevel": "B1"}]}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        parts = res.json()["material"]["parts"]
        self.assertEqual((parts[0]["media"][0]["kind"], parts[1]["expertLevel"]), ("audio", "B1"))
        res = self.as_editor.put(url, {"parts": [{"title": "X", "expertLevel": "A1"}]}, format="json")
        self.assertEqual(res.status_code, 400)                                             # darajada yo'q

        submission = TaskSubmission.objects.create(enrollment=self.enroll(), lesson=lesson,
                                                   submitted_at=timezone.now())
        TaskAnswer.objects.create(submission=submission, part=part, level="B2")
        res = self.as_editor.put(url, {"parts": [{"title": "Faqat yangi"}]}, format="json")
        self.assertEqual((res.status_code, res.json()["error"]["details"]["usage"]), (409, {"taskAnswers": 1}))
        res = self.as_editor.put(url, {"levels": ["C1", "C2"], "parts": [{"id": str(part.pk), "title": "N"}]},
                                 format="json")
        self.assertEqual(res.status_code, 409)                                            # B2 ishlatilgan
        self.assertTrue(AssignmentPart.objects.filter(pk=part.pk).exists())


class ExamTests(Base):
    def setUp(self):
        super().setUp()
        self.exam = self.first.exam
        self.question = ExamQuestion.objects.get()

    def answer(self, question, correct, enrollment=None):
        enrollment = enrollment or self.enroll()
        now = timezone.now()
        attempt = ExamAttempt.objects.create(enrollment=enrollment, exam=self.exam, question_ids=[str(question.pk)],
                                             started_at=now, deadline=now, submitted_at=now, correct=int(correct),
                                             total=1, score=100 if correct else 0, passed=correct)
        ExamAnswer.objects.create(attempt=attempt, question=question,
                                  option=question.options.get(is_correct=correct))
        return attempt

    def test_sozlash_va_royxat(self):
        res = self.as_editor.put(f"{API}/modules/{self.second.pk}/exam", {"questionCount": 5}, format="json")
        self.assertEqual((res.status_code, res.json()["questionCount"]), (201, 5))
        res = self.as_editor.put(f"{API}/modules/{self.second.pk}/exam", {"passScore": 101}, format="json")
        self.assertEqual(res.status_code, 400)
        items = self.as_editor.get(f"{API}/exams?courseId={self.course.pk}").json()["items"]
        self.assertEqual([i["module"]["order"] for i in items], [1, 2])
        self.assertEqual(self.as_editor.delete(f"{API}/modules/{self.second.pk}/exam").status_code, 204)
        self.assertIsNone(self.as_editor.get(f"{API}/modules/{self.second.pk}/exam").json())

    def test_savollar_banki(self):
        url = f"{API}/exams/{self.exam.pk}/questions"
        bad = {"text": "S", "options": [{"text": "A", "isCorrect": True}, {"text": "B", "isCorrect": True}]}
        self.assertEqual(self.as_editor.post(url, bad, format="json").status_code, 400)
        res = self.as_editor.post(url, {"text": "Yangi savol", "difficulty": "hard", "options": [
            {"text": "A", "isCorrect": True}, {"text": "B"}, {"text": "C"}]}, format="json")
        self.assertEqual((res.status_code, res.json()["correctAnswer"]), (201, "A"))
        new = res.json()["id"]

        self.answer(self.question, True)
        self.answer(self.question, False)
        items = self.as_editor.get(url).json()["items"]
        self.assertEqual((items[0]["correctPct"], items[0]["answers"], items[1]["correctPct"]), (50, 2, None))
        self.assertEqual(self.as_editor.get(f"{url}?difficulty=hard&q=yangi").json()["total"], 1)

        res = self.as_editor.delete(f"{API}/exam-questions/{self.question.pk}")
        self.assertEqual(res.status_code, 409)                                         # javob berilgan
        wrong = self.question.options.get(is_correct=False)
        res = self.as_editor.patch(f"{API}/exam-questions/{self.question.pk}", {"options": [
            {"id": str(self.question.options.get(is_correct=True).pk), "text": "To'g'ri", "isCorrect": True},
            {"text": "Yangi variant"}]}, format="json")
        self.assertEqual(res.status_code, 409)                                         # tanlangan variant
        self.assertTrue(type(wrong).objects.filter(pk=wrong.pk).exists())
        res = self.as_editor.patch(f"{API}/exam-questions/{self.question.pk}", {"active": False}, format="json")
        self.assertFalse(res.json()["active"])
        self.assertEqual(self.as_editor.delete(f"{API}/exam-questions/{new}").status_code, 204)

    def test_ochiq_urinishdagi_savol_ochirilmaydi(self):
        now = timezone.now()
        ExamAttempt.objects.create(enrollment=self.enroll(), exam=self.exam, question_ids=[str(self.question.pk)],
                                   started_at=now, deadline=now + timedelta(minutes=30))
        res = self.as_editor.delete(f"{API}/exam-questions/{self.question.pk}")
        self.assertEqual(res.status_code, 409)

    def test_statistika(self):
        enrollment = self.enroll()
        self.answer(self.question, False, enrollment)
        self.answer(self.question, True, enrollment)
        stats = self.as_editor.get(f"{API}/exams/{self.exam.pk}").json()["stats"]
        self.assertEqual((stats["candidates"], stats["attempts"], stats["passRate"], stats["averageScore"]),
                         (1, 2, 100, 50))
        self.assertEqual((stats["hardest"][0]["correctPct"], stats["hardest"][0]["text"]), (50, "Savol?"))
        other = make_group(self.course, title="Bo'sh guruh")
        stats = self.as_editor.get(f"{API}/exams/{self.exam.pk}?groupId={other.pk}").json()["stats"]
        self.assertEqual((stats["candidates"], stats["passRate"]), (0, None))
        res = self.as_editor.delete(f"{API}/modules/{self.first.pk}/exam")
        self.assertEqual(res.status_code, 409)

    def test_excel_import(self):
        from openpyxl import Workbook, load_workbook

        template = self.as_editor.get(f"{API}/exams/{self.exam.pk}/questions/template")
        self.assertEqual(load_workbook(io.BytesIO(template.content)).active["H1"].value, "To'g'ri javob (harf)")

        def xlsx(rows):
            book = Workbook()
            sheet = book.active
            sheet.append(["Savol", "A", "B", "C", "D", "E", "F", "To'g'ri", "Qiyinlik"])
            for row in rows:
                sheet.append(row)
            buffer = io.BytesIO()
            book.save(buffer)
            return SimpleUploadedFile("savollar.xlsx", buffer.getvalue())

        url = f"{API}/exams/{self.exam.pk}/questions/import"
        good = [["Birinchi?", "Ha", "Yo'q", None, None, None, None, "a", "oson"],
                ["Ikkinchi?", "X", "Y", "Z", None, None, None, "C", None]]
        res = self.as_editor.post(f"{url}?dryRun=true", {"file": xlsx(good)}, format="multipart")
        self.assertEqual(res.json(), {"created": 0, "valid": 2})
        self.assertEqual(self.exam.bank.count(), 1)
        res = self.as_editor.post(url, {"file": xlsx(good + [["", "", "", "", "", "", "", "", ""],
                                                             ["Uchinchi?", "Bir", None, None, None, None, None,
                                                              "A", None],
                                                             ["To'rtinchi?", "P", "Q", None, None, None, None, "D",
                                                              "juda"]])}, format="multipart")
        self.assertEqual(res.status_code, 400)
        self.assertEqual([r["row"] for r in res.json()["error"]["details"]["rows"]], [5, 6])
        self.assertEqual(self.exam.bank.count(), 1)                                   # hech narsa saqlanmadi
        res = self.as_editor.post(url, {"file": xlsx(good)}, format="multipart")
        self.assertEqual((res.status_code, res.json()["created"]), (201, 2))
        added = self.exam.bank.order_by("order").last()
        self.assertEqual((added.text, added.difficulty, added.options.get(is_correct=True).text),
                         ("Ikkinchi?", "medium", "Z"))
        res = self.as_editor.post(url, {"file": SimpleUploadedFile("x.xlsx", b"emas")}, format="multipart")
        self.assertEqual(res.status_code, 400)


class DjangoAdminTests(Base):
    def test_yuklangan_fayllar_sahifasi(self):
        from apps.accounts.models import User
        from apps.common.tests.helpers import PASSWORD

        files.store(png(), "image", self.editor)
        self.client.force_login(User.objects.create_superuser(phone="998930000088", password=PASSWORD))
        self.assertEqual(self.client.get("/admin/uploads/media/").status_code, 200)
        media = Media.objects.get()
        self.assertEqual(self.client.get(f"/admin/uploads/media/{media.pk}/change/").status_code, 200)
