"""10b: yakuniy imtihon — test va/yoki namunalarni baholash, formula, urinishlar, qo'shimcha urinish, tavsiya."""
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils import timezone

from apps.admissions.tests.factories import make_group
from apps.certificates.services import issuing
from apps.common.tests.helpers import client_for, make_candidate
from apps.courses.models import (
    Exam, ExamOption, ExamQuestion, ExamSample, Lesson, LessonText, LessonType, Module, SampleMedia,
)
from apps.courses.tests.factories import make_course

from ..models import Enrollment, EnrollmentStatus, ExamAttempt, ExamGrant, LessonProgress, SampleRating
from ..services import assessments, progress


def build_course(has_test=True, has_samples=True, **final):
    """1 bo'lim: matn darsi + bo'lim testi (1 savol). Yakuniy: 2 savol (bankda 2) va 3 namuna (B1, B2, C1)."""
    course = make_course(title="Yakuniy kurs")
    course.modules.all().delete()
    module = Module.objects.create(course=course, title="Yagona", order=1)
    lesson = Lesson.objects.create(module=module, type=LessonType.TEXT, title="matn", order=1)
    LessonText.objects.create(lesson=lesson, body_html="<div>Matn</div>")
    module_exam = Exam.objects.create(module=module, question_count=1, attempts=3, pass_score=50)
    question = ExamQuestion.objects.create(exam=module_exam, text="Bo'lim savoli")
    ExamOption.objects.create(question=question, text="Ha", is_correct=True, order=1)
    ExamOption.objects.create(question=question, text="Yo'q", order=2)
    values = dict(course=course, has_test=has_test, has_samples=has_samples, question_count=2, attempts=2,
                  pass_score=50, sample_pass_score=50, near_points=Decimal("0.5"), time_limit_min=30,
                  shuffle_questions=False, no_return=False)
    values.update(final)
    exam = Exam.objects.create(**values)
    for n in range(2):
        q = ExamQuestion.objects.create(exam=exam, text=f"Yakuniy savol {n}", order=n)
        ExamOption.objects.create(question=q, text="To'g'ri", is_correct=True, order=1)
        ExamOption.objects.create(question=q, text="Xato", order=2)
    samples = []
    for n, level in enumerate(["B1", "B2", "C1"], start=1):
        sample = ExamSample.objects.create(exam=exam, title=f"Namuna {n}", expert_level=level, order=n)
        SampleMedia.objects.create(sample=sample, kind="audio", file=ContentFile(b"ID3", name=f"n{n}.mp3"))
        samples.append(sample)
    return {"course": course, "lesson": lesson, "module_exam": module_exam, "exam": exam, "samples": samples}


class Base(TestCase):
    options = {}

    def setUp(self):
        self.c = build_course(**self.options)
        self.exam = self.c["exam"]
        self.group = make_group(self.c["course"], starts_on=date.today())
        self.user = make_candidate()
        self.enrollment = Enrollment.objects.create(user=self.user, course=self.c["course"], group=self.group)
        self.client = client_for(self.user)
        self.base = f"/api/v1/courses/{self.c['course'].pk}"

    def finish_course(self):
        LessonProgress.objects.update_or_create(enrollment=self.enrollment, lesson=self.c["lesson"],
                                                defaults={"read_at": timezone.now(), "opened_at": timezone.now()})
        attempt = assessments.start_attempt(self.enrollment, self.c["module_exam"].pk)
        question_id = attempt.question_ids[0]
        option = ExamOption.objects.get(question_id=question_id, is_correct=True)
        assessments.answer(self.user, attempt.pk, question_id, option.pk)
        self.assertTrue(assessments.submit(self.user, attempt.pk).passed)

    def start(self):
        res = self.client.post(f"{self.base}/final-exam/attempts")
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()

    def answer_all(self, body, correct=True):
        for question in body["questions"]:
            option = ExamOption.objects.get(question_id=question["id"], is_correct=correct)
            res = self.client.put(f"/api/v1/attempts/{body['id']}/answers/{question['id']}",
                                  {"optionId": str(option.pk)}, format="json")
            self.assertEqual(res.status_code, 200, res.content)

    def rate(self, attempt_id, levels):
        """`levels` — {namuna nomi: daraja}."""
        by_title = {s.title: s for s in self.c["samples"]}
        res = None
        for title, level in levels.items():
            res = self.client.put(f"/api/v1/attempts/{attempt_id}/ratings/{by_title[title].pk}",
                                  {"level": level}, format="json")
            self.assertEqual(res.status_code, 200, res.content)
        return res

    def submit(self, attempt_id):
        res = self.client.post(f"/api/v1/attempts/{attempt_id}/submit")
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()


class FinalExamFlowTests(Base):
    def test_darslar_va_bolim_testi_otilmaguncha_yopiq(self):
        body = self.client.get(f"{self.base}/enrollment").json()
        self.assertEqual(body["finalExam"]["status"], "locked")
        info = self.client.get(f"{self.base}/final-exam").json()
        self.assertEqual(info["access"]["reason"], "final_locked")
        self.assertEqual(info["test"], {"questionCount": 2, "passScore": 50})
        self.assertEqual(info["samples"]["levels"], ["A2", "B1", "B2", "C1"])
        self.assertEqual(info["samples"]["nearPoints"], 0.5)
        res = self.client.post(f"{self.base}/final-exam/attempts")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (422, "FINAL_LOCKED"))
        self.finish_course()
        self.assertEqual(self.client.get(f"{self.base}/final-exam").json()["status"], "available")
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, EnrollmentStatus.ACTIVE)        # yakuniy o'tilmaguncha

    def test_ikki_qism_formula_va_otish(self):
        self.finish_course()
        body = self.start()
        self.assertEqual(body["kind"], "final")
        self.assertEqual(len(body["questions"]), 2)
        self.assertEqual([s["title"] for s in body["samples"]], ["Namuna 1", "Namuna 2", "Namuna 3"])
        self.assertTrue(body["samples"][0]["media"][0]["url"].endswith(".mp3"))
        self.assertNotIn("expert", str(body).lower())                  # rasmiy baho chiqmaydi
        self.assertEqual(self.start()["id"], body["id"])                # ochiq urinish qaytadi
        self.answer_all(body)
        # B1 — aniq (1), B2 → C1 bir pog'ona (0.5), C1 → A2 uch pog'ona (0) = 1.5 / 3 = 50%
        last = self.rate(body["id"], {"Namuna 1": "B1", "Namuna 2": "C1", "Namuna 3": "A2"}).json()
        self.assertEqual(len(last["ratings"]), 3)
        result = self.submit(body["id"])
        self.assertEqual(result["test"], {"correct": 2, "total": 2, "score": 100, "passScore": 50, "passed": True})
        self.assertEqual(result["samples"], {"points": 1.5, "total": 3, "score": 50, "passScore": 50,
                                             "passed": True})
        self.assertTrue(result["passed"])
        self.assertEqual(self.client.get(f"{self.base}/final-exam/result").json()["samples"]["score"], 50)
        enrollment = self.client.get(f"{self.base}/enrollment").json()
        self.assertEqual(enrollment["finalExam"]["status"], "passed")
        self.assertEqual(enrollment["status"], "completed")
        self.assertEqual(issuing.recommendation(progress.recompute(self.enrollment)), (True, []))
        res = self.client.post(f"{self.base}/final-exam/attempts")
        self.assertEqual(res.json()["error"]["code"], "EXAM_PASSED")

    def test_bir_qismdan_otolmasa_otmaydi_va_urinishlar_tugaydi(self):
        self.finish_course()
        for _ in range(2):
            body = self.start()
            self.answer_all(body)                                        # test — 100%
            self.rate(body["id"], {"Namuna 1": "C1", "Namuna 2": "A2"})  # 2 pog'ona — 0, uchinchisi baholanmagan
            result = self.submit(body["id"])
            self.assertEqual((result["passed"], result["test"]["passed"], result["samples"]["score"]),
                             (False, True, 0))
        self.assertEqual((result["attemptsLeft"], result["failed"]), (0, True))
        res = self.client.post(f"{self.base}/final-exam/attempts")
        self.assertEqual(res.json()["error"]["code"], "ATTEMPTS_EXHAUSTED")
        snap = progress.recompute(self.enrollment)
        self.assertEqual(issuing.recommendation(snap)[1], ["yakuniy imtihondan o'tolmadi"])
        # sikl yo'q — material nollanmaydi
        self.assertIsNotNone(LessonProgress.objects.get(enrollment=self.enrollment, lesson=self.c["lesson"]).read_at)
        ExamGrant.objects.create(enrollment=self.enrollment, exam=self.exam, cycle=1, extra=1)
        self.assertEqual(self.client.get(f"{self.base}/final-exam").json()["attemptsLeft"], 1)
        body = self.start()
        self.answer_all(body)
        self.rate(body["id"], {"Namuna 1": "B1", "Namuna 2": "B2", "Namuna 3": "C1"})
        self.assertTrue(self.submit(body["id"])["passed"])

    def test_baholash_xatolari_va_qaytib_bolmaslik(self):
        self.exam.no_return = True
        self.exam.save()
        self.finish_course()
        body = self.start()
        sample = self.c["samples"][0]
        url = f"/api/v1/attempts/{body['id']}/ratings/{sample.pk}"
        res = self.client.put(url, {"level": "D5"}, format="json")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (400, "VALIDATION_ERROR"))
        res = self.client.put(f"/api/v1/attempts/{body['id']}/ratings/{self.c['module_exam'].pk}", {"level": "B1"},
                              format="json")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.put(url, {"level": "B1"}, format="json").status_code, 200)
        res = self.client.put(url, {"level": "B2"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "ANSWER_LOCKED")
        other = client_for(make_candidate(phone="998907770011", pinfl="31234567890123"))
        self.assertEqual(other.put(url, {"level": "B1"}, format="json").status_code, 404)
        self.submit(body["id"])
        res = self.client.put(url, {"level": "B1"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "ATTEMPT_CLOSED")

    def test_vaqt_tugasa_avtomatik_yopiladi(self):
        self.finish_course()
        body = self.start()
        self.rate(body["id"], {"Namuna 1": "B1"})
        ExamAttempt.objects.filter(pk=body["id"]).update(deadline=timezone.now() - timedelta(minutes=5))
        result = self.client.get(f"{self.base}/final-exam/result").json()
        self.assertTrue(result["autoSubmitted"])
        self.assertEqual((result["test"]["score"], result["samples"]["score"]), (0, 33))
        self.assertIsNone(self.client.get(f"{self.base}/final-exam/attempt").json())

    def test_guruh_tugasa_otolmadi(self):
        self.finish_course()
        self.group.starts_on, self.group.ends_on = date.today() - timedelta(days=60), date.today() - timedelta(days=1)
        self.group.save()
        info = self.client.get(f"{self.base}/final-exam").json()
        self.assertEqual((info["status"], info["access"]["reason"]), ("failed", "course_ended"))
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, EnrollmentStatus.SUSPENDED)
        ExamGrant.objects.create(enrollment=self.enrollment, exam=self.exam, cycle=1, extra=1)
        self.assertEqual(self.client.get(f"{self.base}/final-exam").json()["status"], "available")


class SamplesOnlyTests(Base):
    options = {"has_test": False}

    def test_faqat_namunalar(self):
        self.finish_course()
        body = self.start()
        self.assertEqual(body["questions"], [])
        self.rate(body["id"], {"Namuna 1": "B1", "Namuna 2": "B2", "Namuna 3": "B2"})   # 1 + 1 + 0.5
        result = self.submit(body["id"])
        self.assertIsNone(result["test"])
        self.assertEqual((result["samples"]["score"], result["passed"]), (83, True))
        attempt = ExamAttempt.objects.get(pk=body["id"])
        self.assertEqual((attempt.score, attempt.sample_points), (None, Decimal("2.5")))


class TestOnlyTests(Base):
    options = {"has_samples": False}

    def test_faqat_test(self):
        self.finish_course()
        info = self.client.get(f"{self.base}/final-exam").json()
        self.assertIsNone(info["samples"])
        body = self.start()
        self.assertEqual(body["samples"], [])
        self.answer_all(body, correct=False)
        result = self.submit(body["id"])
        self.assertEqual((result["samples"], result["test"]["score"], result["passed"]), (None, 0, False))
        self.assertEqual(SampleRating.objects.count(), 0)


class NoFinalTests(Base):
    options = {"has_test": False}

    def test_yakuniysiz_kurs_va_bosh_qism(self):
        ExamSample.objects.update(active=False)           # namunalar nofaol → imtihon to'smaydi
        self.finish_course()
        body = self.client.get(f"{self.base}/enrollment").json()
        self.assertIsNone(body["finalExam"])
        self.assertEqual(body["status"], "completed")
        res = self.client.get(f"{self.base}/final-exam")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (404, "NOT_FOUND"))
        self.assertEqual(self.client.post(f"{self.base}/final-exam/attempts").status_code, 404)

    def test_formula(self):
        levels = ["A2", "B1", "B2", "C1"]
        near = Decimal("0.25")
        self.assertEqual(assessments.sample_points("B1", "B1", levels, near), 1)
        self.assertEqual(assessments.sample_points("B2", "B1", levels, near), near)
        self.assertEqual(assessments.sample_points("C1", "B1", levels, near), 0)
        self.assertEqual(assessments.sample_points(None, "B1", levels, near), 0)
        self.assertEqual(assessments.percent(Decimal("2.5"), 4), 63)           # 62.5 → 63 (yuqoriga)
        self.assertEqual(assessments.percent(Decimal(0), 0), 0)
