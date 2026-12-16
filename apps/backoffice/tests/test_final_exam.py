"""Admin API 10b: yakuniy imtihon sozlamalari, namunalar (+fayllar), bank, statistika, qo'shimcha urinish,
sertifikat tavsiyasi."""
from datetime import date

from django.test import TestCase
from django.utils import timezone

from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import CacheClearMixin, make_candidate, make_staff
from apps.courses.models import ExamOption, ExamSample
from apps.learning.models import Enrollment, ExamAttempt, LessonProgress, SampleRating
from apps.learning.services import assessments
from apps.learning.tests.test_final_exam import build_course

from .test_auth import API, admin_client
from .test_content import png


class FinalExamAdminTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.c = build_course()
        self.course, self.exam = self.c["course"], self.c["exam"]
        self.editor = admin_client(make_staff(phone="998935550010", role="Kontent menejeri"))
        self.admin = admin_client(make_staff(phone="998935559999"))

    def upload(self):
        res = self.editor.post(f"{API}/uploads", {"file": png(), "kind": "image"}, format="multipart")
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()["id"]

    def test_sozlash_va_validatsiya(self):
        url = f"{API}/courses/{self.course.pk}/final-exam"
        body = self.editor.get(url).json()
        self.assertEqual((body["final"], body["module"], body["samplesActive"], body["bankActive"]),
                         (True, None, 3, 2))
        res = self.editor.put(url, {"hasTest": False, "hasSamples": False}, format="json")
        self.assertEqual(res.status_code, 400)
        res = self.editor.put(url, {"levels": ["B1", "B2"]}, format="json")             # C1 namunada bor
        self.assertEqual(res.status_code, 400)
        res = self.editor.put(url, {"nearPoints": "0.25", "samplePassScore": 60, "sampleCount": 2}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["nearPoints"], res.json()["sampleCount"]), (0.25, 2))
        # /exams ro'yxatida faqat bo'lim testlari; bank endpointlari yakuniyda ham ishlaydi
        ids = [row["id"] for row in self.editor.get(f"{API}/exams").json()["items"]]
        self.assertNotIn(str(self.exam.pk), ids)
        self.assertEqual(self.editor.get(f"{API}/exams/{self.exam.pk}/questions").json()["total"], 2)
        # yangi kursda — yaratish
        other = build_course()["course"]
        other.final_exam.delete()
        self.assertEqual(self.editor.get(f"{API}/courses/{other.pk}/final-exam").content, b"null")
        res = self.editor.put(f"{API}/courses/{other.pk}/final-exam", {"hasSamples": True}, format="json")
        self.assertEqual((res.status_code, res.json()["timeLimitMin"], res.json()["hasTest"]), (201, 60, True))
        issues = self.editor.get(f"{API}/courses/{other.pk}").json().get("issues") or []
        codes = {item["code"] for item in issues}
        self.assertTrue({"final_small_bank", "final_no_samples"} <= codes, issues)
        self.assertEqual(self.editor.delete(f"{API}/courses/{other.pk}/final-exam").status_code, 204)

    def test_namunalar_crud(self):
        url = f"{API}/exams/{self.exam.pk}/samples"
        res = self.editor.post(url, {"title": "Yangi", "expertLevel": "B2"}, format="json")
        self.assertEqual(res.status_code, 400)                                           # fayl yo'q
        res = self.editor.post(url, {"title": "Yangi", "expertLevel": "X9", "media": [{"mediaId": self.upload()}]},
                               format="json")
        self.assertEqual(res.status_code, 400)
        res = self.editor.post(url, {"title": "Yangi", "expertLevel": "B2", "media": [{"mediaId": self.upload()}]},
                               format="json")
        self.assertEqual(res.status_code, 201, res.content)
        sample = res.json()
        self.assertEqual((sample["media"][0]["kind"], sample["expertLevel"]), ("image", "B2"))
        res = self.editor.patch(f"{API}/exam-samples/{sample['id']}", {"active": False}, format="json")
        self.assertFalse(res.json()["active"])
        self.assertEqual(len(self.editor.get(url).json()["items"]), 4)
        self.assertEqual(self.editor.delete(f"{API}/exam-samples/{sample['id']}").status_code, 204)
        module_exam = self.c["module_exam"]
        self.assertEqual(self.editor.get(f"{API}/exams/{module_exam.pk}/samples").status_code, 404)

    def test_talaba_natijasi_statistika_himoya_va_tavsiya(self):
        group = make_group(self.course, starts_on=date.today())
        user = make_candidate()
        enrollment = Enrollment.objects.create(user=user, course=self.course, group=group)
        LessonProgress.objects.create(enrollment=enrollment, lesson=self.c["lesson"], read_at=timezone.now())
        attempt = assessments.start_attempt(enrollment, self.c["module_exam"].pk)
        right = ExamOption.objects.get(question_id=attempt.question_ids[0], is_correct=True)
        assessments.answer(user, attempt.pk, attempt.question_ids[0], right.pk)
        assessments.submit(user, attempt.pk)
        rows = self.admin.get(f"{API}/groups/{group.pk}/certificates").json()["items"]
        self.assertEqual(rows[0]["reasons"], ["yakuniy imtihon topshirilmagan"])
        self.assertEqual(rows[0]["finalExam"]["status"], "available")

        final = assessments.start_final(enrollment)
        sample = ExamSample.objects.get(pk=final.sample_ids[0])
        assessments.rate(user, final.pk, sample.pk, sample.expert_level)
        # ochiq urinishga tushgan / baholangan namuna o'chirilmaydi, darajasi olib tashlanmaydi
        res = self.editor.delete(f"{API}/exam-samples/{sample.pk}")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "CONTENT_IN_USE"))
        assessments.submit(user, final.pk)
        self.assertEqual(SampleRating.objects.count(), 1)
        stats = self.editor.get(f"{API}/exams/{self.exam.pk}").json()["stats"]
        rated = next(row for row in stats["samples"] if row["id"] == str(sample.pk))
        self.assertEqual((rated["ratings"], rated["exactPct"]), (1, 100))
        self.assertEqual(stats["averageSampleScore"], 33)
        res = self.editor.delete(f"{API}/courses/{self.course.pk}/final-exam")
        self.assertEqual(res.status_code, 409)

        attempts = self.admin.get(f"{API}/candidates/{enrollment.pk}/exams").json()["items"]
        self.assertEqual([row["final"] for row in attempts], [False, True])
        recent = self.admin.get(f"{API}/dashboard").json()
        self.assertEqual([row["final"] for row in recent["exams"]], [True, False])
        # urinishlar tugadi → qo'shimcha urinish (yakuniy imtihon id'si bilan)
        second = assessments.start_final(enrollment)
        assessments.submit(user, second.pk)
        body = self.admin.get(f"{API}/candidates/{enrollment.pk}").json()
        self.assertEqual(body["finalExam"]["status"], "failed")
        res = self.admin.post(f"{API}/candidates/{enrollment.pk}/extra-attempt", {"examId": str(self.exam.pk)},
                              format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["status"], res.json()["attemptsLeft"]), ("available", 1))
        rows = self.admin.get(f"{API}/groups/{group.pk}/certificates").json()["items"]
        self.assertEqual(rows[0]["reasons"], ["yakuniy imtihon topshirilmagan"])
        self.assertEqual(ExamAttempt.objects.filter(exam=self.exam).count(), 2)

    def test_qoshimcha_urinish_yopiq_yakuniyga_berilmaydi(self):
        group = make_group(self.course, starts_on=date.today())
        enrollment = Enrollment.objects.create(user=make_candidate(), course=self.course, group=group)
        res = self.admin.post(f"{API}/candidates/{enrollment.pk}/extra-attempt", {"examId": str(self.exam.pk)},
                              format="json")
        self.assertEqual(res.status_code, 422)
        self.assertIn("Yakuniy imtihon hali ochilmagan", res.json()["error"]["message"])
