"""7a: darslar zanjiri, progress, material (spets 5.3–5.4 + foydalanuvchi qarorlari)."""
import tempfile
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import client_for, make_candidate, make_mentor
from apps.courses.models import (
    AssignmentPart, Exam, ExamOption, ExamQuestion, Lesson, LessonAssignment, LessonPdf, LessonQuiz, LessonText,
    LessonType, LessonVideo, LessonZoom, Module, QuizOption, QuizQuestion, Slide,
)
from apps.courses.tests.factories import make_course

from ..models import Enrollment, LessonProgress
from ..services import live

TINY_PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15"
            b"\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84\x00\x00\x00"
            b"\x00IEND\xaeB`\x82")


def build_course():
    """1-bo'lim: video → matn → PDF (3 bet) → slaydlar (2) → jonli dars; test (1 savol). 2-bo'lim: matn."""
    course = make_course(title="Zanjir kursi")
    course.modules.all().delete()
    first = Module.objects.create(course=course, title="Birinchi", order=1)
    lessons = {}

    def add(kind, title, order, module=first):
        lessons[title] = Lesson.objects.create(module=module, type=kind, title=title, order=order)
        return lessons[title]

    LessonVideo.objects.create(lesson=add(LessonType.ZOOM_VIDEO, "video", 1), source="url",
                               url="https://example.uz/v.mp4", duration_sec=100)
    LessonText.objects.create(lesson=add(LessonType.TEXT, "matn", 2), body_html="<div>Salom</div>")
    pdf = LessonPdf(lesson=add(LessonType.PDF, "pdf", 3))
    pdf.file.save("a.pdf", ContentFile(b"%PDF-1.4"), save=False)
    pdf.page_count = 3
    LessonPdf.objects.bulk_create([pdf])          # sahifa sonini qo'lda (pypdf'siz)
    slides = add(LessonType.SLIDES, "slaydlar", 4)
    for n in (1, 2):
        Slide.objects.create(lesson=slides, order=n, image=ContentFile(TINY_PNG, name=f"s{n}.png"), note=f"izoh {n}")
    LessonZoom.objects.create(lesson=add(LessonType.ZOOM, "jonli", 5), agenda="Savol-javob")
    exam = Exam.objects.create(module=first)
    question = ExamQuestion.objects.create(exam=exam, text="Savol?")
    ExamOption.objects.create(question=question, text="Ha", is_correct=True)
    ExamOption.objects.create(question=question, text="Yo'q")
    second = Module.objects.create(course=course, title="Ikkinchi", order=2)
    LessonText.objects.create(lesson=add(LessonType.TEXT, "keyingi", 1, second), body_html="<div>Keyin</div>")
    return course, lessons, exam


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ChainTests(TestCase):
    def setUp(self):
        self.course, self.lessons, self.exam = build_course()
        self.group = make_group(self.course, starts_on=date.today())
        self.mentor = make_mentor(phone="998935551111")
        self.group.mentors.add(self.mentor)
        self.user = make_candidate()
        Enrollment.objects.create(user=self.user, course=self.course, group=self.group)
        self.client = client_for(self.user)
        self.base = f"/api/v1/courses/{self.course.pk}"

    def state(self):
        res = self.client.get(f"{self.base}/enrollment")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        return body, {item["lessonId"]: item for item in body["lessons"]}

    def status_of(self, title):
        return self.state()[1][str(self.lessons[title].pk)]["status"]

    def progress(self, title, **data):
        return self.client.patch(f"{self.base}/lessons/{self.lessons[title].pk}/progress", data, format="json")

    def complete(self, title):
        return self.client.post(f"{self.base}/lessons/{self.lessons[title].pk}/complete")

    def material(self, title):
        return self.client.get(f"{self.base}/lessons/{self.lessons[title].pk}/material")

    def rewind(self, title, seconds):
        """Video so'rovlari orasida real vaqt o'tgandek qilish."""
        LessonProgress.objects.filter(lesson=self.lessons[title]).update(
            last_progress_at=timezone.now() - timedelta(seconds=seconds))

    def finish_first_lessons(self):
        for step in range(7):
            self.rewind("video", 20)
            self.progress("video", watchedSeconds=15 * (step + 1), duration=100)
        self.complete("matn")
        self.progress("pdf", pagesViewed=3)
        self.progress("slaydlar", slidesViewed=2)

    # ------------------------------------------------------------------ zanjir

    def test_boshida_faqat_birinchi_dars_ochiq(self):
        body, lessons = self.state()
        self.assertEqual([item["status"] for item in body["lessons"]],
                         ["current", "locked", "locked", "locked", "locked", "locked"])
        self.assertEqual(body["nextLessonId"], str(self.lessons["video"].pk))
        self.assertEqual((body["started"], body["progress"], body["status"]), (True, 0, "active"))
        self.assertEqual(body["group"]["mentors"], [self.mentor.full_name])
        self.assertEqual(body["exams"], [{"examId": str(self.exam.pk), "moduleId": str(self.exam.module_id),
                                          "status": "locked", "attemptsUsed": 0, "attemptsAllowed": 3,
                                          "attemptsLeft": 3, "cycle": 1, "bestScore": None,
                                          "inProgress": False}])

    def test_yopiq_darsga_progress_va_material_yoq(self):
        res = self.progress("pdf", pagesViewed=1)
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (422, "LESSON_LOCKED"))
        self.assertEqual(self.material("matn").json()["error"]["code"], "LESSON_LOCKED")
        self.assertEqual(self.complete("matn").json()["error"]["code"], "LESSON_LOCKED")

    def test_guruh_boshlanmagan_bolsa_hammasi_yopiq(self):
        self.group.starts_on = date.today() + timedelta(days=3)
        self.group.save()
        body, _ = self.state()
        self.assertFalse(body["started"])
        self.assertEqual({item["status"] for item in body["lessons"]}, {"locked"})
        error = self.material("video").json()["error"]
        self.assertEqual(error["code"], "LESSON_LOCKED")
        self.assertIn("boshlanmagan", error["message"])

    def test_video_soxta_progressga_qarshi(self):
        res = self.progress("video", watchedSeconds=100, duration=5)     # birinchi so'rovda 100 s — yo'q
        lesson = {i["lessonId"]: i for i in res.json()["lessons"]}[str(self.lessons["video"].pk)]
        self.assertEqual(lesson["watchedSeconds"], 15)
        self.progress("video", watchedSeconds=90)                       # darhol — real vaqt o'tmagan
        self.assertLessEqual(LessonProgress.objects.get(lesson=self.lessons["video"]).watched_seconds, 17)
        self.rewind("video", 10)
        self.progress("video", watchedSeconds=5)                        # kamaymaydi
        self.assertGreaterEqual(LessonProgress.objects.get(lesson=self.lessons["video"]).watched_seconds, 15)
        self.rewind("video", 1000)
        self.progress("video", watchedSeconds=5000)                     # uzunlik serverdan: 100
        self.assertEqual(LessonProgress.objects.get(lesson=self.lessons["video"]).watched_seconds, 100)
        self.assertEqual(self.status_of("video"), "completed")
        self.assertEqual(self.status_of("matn"), "current")

    def test_video_95_foizda_bajariladi(self):
        self.progress("video", watchedSeconds=10)
        self.rewind("video", 100)
        self.progress("video", watchedSeconds=94)
        self.assertEqual(self.status_of("video"), "current")
        self.rewind("video", 100)
        res = self.progress("video", watchedSeconds=95)
        lesson = {i["lessonId"]: i for i in res.json()["lessons"]}[str(self.lessons["video"].pk)]
        self.assertEqual((lesson["status"], lesson["videoCompleted"], lesson["taskDone"]), ("completed", True, False))

    def test_matn_pdf_slaydlar(self):
        self.finish_first_lessons()
        _, lessons = self.state()
        for title in ("video", "matn", "pdf", "slaydlar"):
            self.assertEqual(lessons[str(self.lessons[title].pk)]["status"], "completed", title)
            self.assertEqual(lessons[str(self.lessons[title].pk)]["taskDone"], title != "video")
        self.assertEqual(lessons[str(self.lessons["pdf"].pk)]["pagesViewed"], 3)

    def test_pdf_va_slayd_chegaradan_oshmaydi_va_qisman(self):
        self.finish_first_lessons()
        self.assertEqual(LessonProgress.objects.get(lesson=self.lessons["slaydlar"]).slides_viewed, 2)
        # yangi talaba: qisman ko'rgan
        other = make_candidate(phone="998901119999", pinfl="30101900009999")
        Enrollment.objects.create(user=other, course=self.course, group=self.group)
        self.client = client_for(other)
        for step in range(7):
            self.rewind("video", 20)
            self.progress("video", watchedSeconds=15 * (step + 1))
        self.complete("matn")
        self.progress("pdf", pagesViewed=99)
        self.assertEqual(LessonProgress.objects.get(enrollment__user=other, lesson=self.lessons["pdf"]).pages_viewed, 3)
        self.progress("slaydlar", slidesViewed=1)
        self.assertEqual(self.status_of("slaydlar"), "current")

    def test_notogri_tur_va_maydon(self):
        self.assertEqual(self.complete("video").json()["error"]["code"], "WRONG_LESSON_TYPE")
        res = self.progress("video")
        self.assertEqual((res.status_code, res.json()["error"]["details"]["fields"]),
                         (400, {"watchedSeconds": ["Bu maydon majburiy."]}))
        self.assertEqual(self.progress("video", watchedSeconds=-1).status_code, 400)
        self.finish_first_lessons()
        self.assertEqual(self.progress("matn", pagesViewed=1).json()["error"]["code"], "WRONG_LESSON_TYPE")
        self.assertEqual(self.complete("matn").status_code, 200)          # qayta bosish — xato emas

    def test_jonli_dars_otkazilganda_hamma_uchun_bajariladi(self):
        self.finish_first_lessons()
        self.assertEqual(self.status_of("jonli"), "current")
        self.assertEqual(self.complete("jonli").json()["error"]["code"], "LIVE_NOT_HELD")
        session = self.group.live_sessions.get()
        session.join_url, session.starts_at = "https://zoom.us/j/1", timezone.now()
        session.save()
        content = self.material("jonli").json()["content"]
        self.assertEqual((content["joinUrl"], content["held"], content["agenda"]), ("https://zoom.us/j/1", False,
                                                                                     "Savol-javob"))
        self.assertTrue(content["startsAt"].endswith("+05:00"))
        live.mark_held(session, self.mentor)
        self.assertEqual(self.status_of("jonli"), "completed")             # qatnashmagan bo'lsa ham
        self.assertEqual(self.complete("jonli").status_code, 200)
        session.recording_url = "https://example.uz/yozuv.mp4"
        session.save()
        content = self.material("jonli").json()["content"]
        self.assertEqual((content["joinUrl"], content["held"], content["recordingUrl"]),
                         (None, True, "https://example.uz/yozuv.mp4"))

    def test_jonli_dars_havolasi_orqada_qolganga_ham_ochiq(self):
        session = self.group.live_sessions.get()
        session.join_url = "https://zoom.us/j/2"
        session.save()
        self.assertEqual(self.status_of("jonli"), "locked")
        res = self.material("jonli")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["content"]["joinUrl"], "https://zoom.us/j/2")

    def test_keyingi_bolim_test_otilgunicha_yopiq(self):
        self.finish_first_lessons()
        live.mark_held(self.group.live_sessions.get(), self.mentor)
        body, lessons = self.state()
        self.assertEqual(body["exams"][0]["status"], "available")
        self.assertEqual(lessons[str(self.lessons["keyingi"].pk)]["status"], "locked")
        # bankda faol savol yo'q — test to'smaydi
        self.exam.bank.update(active=False)
        self.assertEqual(self.status_of("keyingi"), "current")
        self.complete("keyingi")
        body, _ = self.state()
        self.assertEqual((body["status"], body["progress"], body["exams"]), ("completed", 100, []))

    def test_ochilgan_dars_qayta_yopilmaydi(self):
        self.progress("video", watchedSeconds=10)                 # video ochilgan
        new = Lesson.objects.create(module=self.lessons["video"].module, type=LessonType.TEXT,
                                    title="yangi", order=0)        # oldiga yangi dars
        LessonText.objects.create(lesson=new, body_html="<div>Yangi</div>")
        _, lessons = self.state()
        self.assertEqual(lessons[str(new.pk)]["status"], "current")
        self.assertEqual(lessons[str(self.lessons["video"].pk)]["status"], "current")

    def test_bajarilgan_dars_bajarilgan_qoladi(self):
        self.finish_first_lessons()
        Slide.objects.create(lesson=self.lessons["slaydlar"], order=3, image=ContentFile(TINY_PNG, name="s3.png"))
        self.assertEqual(self.status_of("slaydlar"), "completed")

    def test_material_turlari(self):
        video = self.material("video").json()
        self.assertEqual((video["type"], video["status"]), ("zoom_video", "current"))
        self.assertEqual(video["content"]["url"], "https://example.uz/v.mp4")
        self.assertEqual((video["content"]["requiredSeconds"], video["content"]["noSeek"]), (95, True))
        self.finish_first_lessons()
        self.assertEqual(self.material("matn").json()["content"]["bodyHtml"], "<div>Salom</div>")
        pdf = self.material("pdf").json()["content"]
        self.assertTrue(pdf["url"].startswith("http://testserver/media/"))
        self.assertEqual((pdf["pageCount"], pdf["downloadable"]), (3, False))
        slides = self.material("slaydlar").json()["content"]["slides"]
        self.assertEqual([slide["note"] for slide in slides], ["izoh 1", "izoh 2"])

    def test_begona_va_notogri_idlar(self):
        self.assertEqual(self.client.get("/api/v1/courses/abc/enrollment").json()["error"]["code"], "NOT_ENROLLED")
        other_course = make_course(title="Boshqa")
        res = self.client.get(f"/api/v1/courses/{other_course.pk}/enrollment")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (404, "NOT_ENROLLED"))
        self.assertEqual(self.client.get(f"{self.base}/lessons/abc/material").status_code, 404)
        foreign = other_course.modules.first().lessons.first()
        self.assertEqual(self.client.get(f"{self.base}/lessons/{foreign.pk}/material").status_code, 404)
        self.assertEqual(client_for(make_candidate(phone="998901118888", pinfl="30101900008888"))
                         .get(f"{self.base}/enrollment").status_code, 404)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class EnrollmentsListTests(TestCase):
    def setUp(self):
        self.user = make_candidate()
        self.client = client_for(self.user)

    def test_kurslarim_va_tekin_kurs(self):
        free = make_course(title="A tekin", access="open")
        free.modules.exclude(order=1).delete()
        Enrollment.objects.create(user=self.user, course=free)
        paid = make_course(title="B pullik")
        Enrollment.objects.create(user=self.user, course=paid, group=make_group(paid))
        body = self.client.get("/api/v1/enrollments").json()
        self.assertEqual([item["course"] for item in body], ["A tekin", "B pullik"])
        self.assertTrue(body[0]["started"])
        self.assertIsNone(body[0]["group"])
        self.assertEqual(body[0]["lessons"][0]["status"], "current")
        self.assertFalse(body[1]["started"])                 # guruh 30 kundan keyin boshlanadi
        self.assertEqual(body[1]["group"]["title"], "Sinov guruhi")

    def test_kursga_oxirgi_oqish(self):
        course = make_course()
        old = make_group(course, title="Eski", starts_on=date.today() - timedelta(days=200),
                         ends_on=date.today() - timedelta(days=100))
        Enrollment.objects.create(user=self.user, course=course, group=old)
        Enrollment.objects.create(user=self.user, course=course, group=make_group(course, title="Yangi"))
        body = self.client.get("/api/v1/enrollments").json()
        self.assertEqual([item["group"]["title"] for item in body], ["Yangi"])

    def test_material_javob_kalitlarini_bermaydi(self):
        course = make_course()
        Enrollment.objects.create(user=self.user, course=course, group=make_group(course, starts_on=date.today()))
        module = course.modules.first()
        # zanjirni chetlab o'tish: hamma darslarni ochilgan deb belgilaymiz
        enrollment = Enrollment.objects.get(user=self.user)
        for lesson in module.lessons.all():
            LessonProgress.objects.create(enrollment=enrollment, lesson=lesson, opened_at=timezone.now())
        task = module.lessons.get(type=LessonType.TASK)
        quiz = module.lessons.get(type=LessonType.QUIZ)
        raw = str(self.client.get(f"/api/v1/courses/{course.pk}/lessons/{task.pk}/material").json())
        part = AssignmentPart.objects.get(assignment=LessonAssignment.objects.get(lesson=task))
        self.assertIn(part.title, raw)
        self.assertNotIn("expert", raw.lower())
        raw = str(self.client.get(f"/api/v1/courses/{course.pk}/lessons/{quiz.pk}/material").json())
        self.assertIn("questionCount", raw)
        self.assertNotIn("isCorrect", raw)
        self.assertTrue(QuizOption.objects.filter(question__quiz=LessonQuiz.objects.get(lesson=quiz)).exists())
        self.assertTrue(QuizQuestion.objects.exists())


class NoExamModuleTests(TestCase):
    """Bo'limda test yo'q (video + matn): ikkalasi tugashi bilan keyingi bo'lim ochiladi."""

    def setUp(self):
        self.course = make_course(title="Testsiz kurs")
        self.course.modules.all().delete()
        first = Module.objects.create(course=self.course, title="Birinchi", order=1)
        self.video = Lesson.objects.create(module=first, type=LessonType.ZOOM_VIDEO, title="video", order=1)
        LessonVideo.objects.create(lesson=self.video, source="url", url="https://example.uz/v.mp4", duration_sec=20)
        self.text = Lesson.objects.create(module=first, type=LessonType.TEXT, title="matn", order=2)
        LessonText.objects.create(lesson=self.text, body_html="<div>Salom</div>")
        second = Module.objects.create(course=self.course, title="Ikkinchi", order=2)
        self.next = Lesson.objects.create(module=second, type=LessonType.TEXT, title="keyingi", order=1)
        LessonText.objects.create(lesson=self.next, body_html="<div>Keyin</div>")
        group = make_group(self.course, starts_on=date.today())
        Enrollment.objects.create(user=make_candidate(), course=self.course, group=group)
        self.client = client_for(Enrollment.objects.get().user)
        self.base = f"/api/v1/courses/{self.course.pk}"

    def statuses(self):
        body = self.client.get(f"{self.base}/enrollment").json()
        return [item["status"] for item in body["lessons"]], body["exams"]

    def test_video_va_matndan_keyin_keyingi_bolim(self):
        self.assertEqual(self.statuses(), (["current", "locked", "locked"], []))
        LessonProgress.objects.filter(lesson=self.video).update(last_progress_at=timezone.now() - timedelta(seconds=30))
        self.client.patch(f"{self.base}/lessons/{self.video.pk}/progress", {"watchedSeconds": 20, "duration": 20},
                          format="json")
        self.assertEqual(self.statuses()[0], ["completed", "current", "locked"])      # matn tugamagan — yopiq
        self.client.post(f"{self.base}/lessons/{self.text.pk}/complete")
        self.assertEqual(self.statuses()[0], ["completed", "completed", "current"])   # keyingi bo'lim ochildi
        self.assertEqual(self.client.get(f"{self.base}/lessons/{self.next.pk}/material").status_code, 200)

    def test_bankda_savolsiz_test_ham_tosmaydi(self):
        Exam.objects.create(module=self.course.modules.get(order=1))                  # test bor, savoli yo'q
        self.statuses()                                                               # progress qatorlari ochiladi
        LessonProgress.objects.filter(lesson=self.video).update(last_progress_at=timezone.now() - timedelta(seconds=30))
        self.client.patch(f"{self.base}/lessons/{self.video.pk}/progress", {"watchedSeconds": 20, "duration": 20},
                          format="json")
        self.client.post(f"{self.base}/lessons/{self.text.pk}/complete")
        self.assertEqual(self.statuses(), (["completed", "completed", "current"], []))
