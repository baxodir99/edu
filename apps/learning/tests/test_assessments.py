"""7b: kichik test, topshiriq + mentor, bo'lim testi (urinishlar, sikl, vaqt) — spets 5.5–5.7."""
import tempfile
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import PASSWORD, client_for, make_candidate
from apps.courses.models import (
    AssignmentPart, Exam, ExamOption, ExamQuestion, Lesson, LessonAssignment, LessonQuiz, LessonText, LessonType,
    LessonVideo, Module, PartMedia, QuizOption, QuizQuestion,
)
from apps.courses.tests.factories import make_course

from ..models import Enrollment, ExamAttempt, LessonProgress, TaskStatus, TaskSubmission
from ..services import assessments


def build_course():
    """1-bo'lim: video → kichik test (4 tur) → topshiriq (2 qism); test: bankda 4, urinishda 3, 2 urinish.
    2-bo'lim: matn."""
    course = make_course(title="Baholash kursi")
    course.modules.all().delete()
    first = Module.objects.create(course=course, title="Birinchi", order=1)
    video = Lesson.objects.create(module=first, type=LessonType.ZOOM_VIDEO, title="video", order=1)
    LessonVideo.objects.create(lesson=video, source="url", url="https://example.uz/v.mp4", duration_sec=100)

    quiz_lesson = Lesson.objects.create(module=first, type=LessonType.QUIZ, title="kichik test", order=2)
    quiz = LessonQuiz.objects.create(lesson=quiz_lesson)
    single = QuizQuestion.objects.create(quiz=quiz, kind="single", text="Bitta?", order=1)
    right = QuizOption.objects.create(question=single, text="To'g'ri", is_correct=True)
    QuizOption.objects.create(question=single, text="Noto'g'ri")
    multi = QuizQuestion.objects.create(quiz=quiz, kind="multi", text="Bir nechta?", order=2)
    m1 = QuizOption.objects.create(question=multi, text="A", is_correct=True)
    m2 = QuizOption.objects.create(question=multi, text="B", is_correct=True)
    m3 = QuizOption.objects.create(question=multi, text="C")
    match = QuizQuestion.objects.create(quiz=quiz, kind="match", text="Moslang", order=3)
    p1 = QuizOption.objects.create(question=match, text="Tez", match_key="Fluency")
    p2 = QuizOption.objects.create(question=match, text="Aniq", match_key="Accuracy")
    short = QuizQuestion.objects.create(quiz=quiz, kind="short", text="Daraja?", answer_text="B2", order=4)

    task_lesson = Lesson.objects.create(module=first, type=LessonType.TASK, title="topshiriq", order=3)
    task = LessonAssignment.objects.create(lesson=task_lesson, needs_review=True)
    part_a = AssignmentPart.objects.create(assignment=task, title="Namuna 1", expert_level="B2", order=1)
    part_b = AssignmentPart.objects.create(assignment=task, title="Namuna 2", expert_level="C1", order=2)
    PartMedia.objects.create(part=part_a, kind="audio", file=ContentFile(b"RIFF", name="a.mp3"))

    exam = Exam.objects.create(module=first, question_count=3, attempts=2, time_limit_min=1, pass_score=60)
    for n in range(4):
        q = ExamQuestion.objects.create(exam=exam, text=f"Savol {n}", order=n)
        ExamOption.objects.create(question=q, text="Ha", is_correct=True, order=1)
        ExamOption.objects.create(question=q, text="Yo'q", order=2)
    second = Module.objects.create(course=course, title="Ikkinchi", order=2)
    after = Lesson.objects.create(module=second, type=LessonType.TEXT, title="keyingi", order=1)
    LessonText.objects.create(lesson=after, body_html="<div>Keyin</div>")
    good = {str(single.pk): str(right.pk), str(multi.pk): [str(m1.pk), str(m2.pk)],
            str(match.pk): {str(p1.pk): "Fluency", str(p2.pk): "Accuracy"}, str(short.pk): "  b 2 "}
    bad = dict(good, **{str(multi.pk): [str(m1.pk), str(m3.pk)], str(short.pk): "C1"})
    return {"course": course, "video": video, "quiz": quiz_lesson, "task": task_lesson, "exam": exam,
            "after": after, "parts": (part_a, part_b), "good": good, "bad": bad, "quiz_obj": quiz}


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class Base(TestCase):
    def setUp(self):
        self.c = build_course()
        self.group = make_group(self.c["course"], starts_on=date.today())
        self.user = make_candidate()
        self.enrollment = Enrollment.objects.create(user=self.user, course=self.c["course"], group=self.group)
        self.client = client_for(self.user)
        self.base = f"/api/v1/courses/{self.c['course'].pk}"

    def watch(self):
        """Videoni to'liq ko'rgan qilish (video himoyasi test_progress'da)."""
        LessonProgress.objects.update_or_create(enrollment=self.enrollment, lesson=self.c["video"],
                                                defaults={"watched_seconds": 100, "opened_at": timezone.now()})

    def statuses(self):
        body = self.client.get(f"{self.base}/enrollment").json()
        return body, {item["lessonId"]: item["status"] for item in body["lessons"]}

    def status_of(self, key):
        return self.statuses()[1][str(self.c[key].pk)]

    def check(self, answers):
        return self.client.post(f"{self.base}/lessons/{self.c['quiz'].pk}/check", {"answers": answers},
                                format="json")

    def send_task(self, ratings=None, **extra):
        a, b = self.c["parts"]
        ratings = ratings if ratings is not None else {str(a.pk): "B1", str(b.pk): "C1"}
        return self.client.post(f"{self.base}/lessons/{self.c['task'].pk}/submission",
                                {"ratings": ratings, **extra}, format="json")

    def finish_module(self):
        self.watch()
        self.check(self.c["good"])
        self.send_task()

    # bo'lim testi
    @property
    def quiz_url(self):
        return f"{self.base}/quizzes/{self.c['exam'].pk}"

    def start(self):
        return self.client.post(f"{self.quiz_url}/attempts")

    def answer_all(self, attempt, correct=True):
        for question in attempt["questions"]:
            option = ExamOption.objects.get(question_id=question["id"], is_correct=correct)
            res = self.client.put(f"/api/v1/attempts/{attempt['id']}/answers/{question['id']}",
                                  {"optionId": str(option.pk)}, format="json")
            self.assertEqual(res.status_code, 200, res.content)

    def take(self, correct=True):
        attempt = self.start().json()
        self.answer_all(attempt, correct)
        return self.client.post(f"/api/v1/attempts/{attempt['id']}/submit").json()


class QuizTests(Base):
    def test_savollar_javobsiz(self):
        self.watch()
        res = self.client.get(f"{self.base}/lessons/{self.c['quiz'].pk}/check")
        self.assertEqual(res.status_code, 200)
        raw = res.content.decode()
        for secret in ("isCorrect", "matchKey", "answerText", "Fluency\", \"text"):
            self.assertNotIn(secret, raw)
        body = res.json()
        self.assertEqual(body["passScore"], 70)
        self.assertEqual([q["kind"] for q in body["questions"]], ["single", "multi", "match", "short"])
        self.assertEqual(body["questions"][2]["keys"], ["Accuracy", "Fluency"])
        self.assertEqual(body["questions"][3]["options"], [])

    def test_yopiq_va_toliq_emas(self):
        self.assertEqual(self.check(self.c["good"]).json()["error"]["code"], "LESSON_LOCKED")
        self.watch()
        partial = dict(list(self.c["good"].items())[:2])
        res = self.check(partial)
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (400, "VALIDATION_ERROR"))
        self.assertEqual(self.check([1, 2]).status_code, 400)

    def test_otolmasa_qayta_yechadi_otsa_kalit(self):
        self.watch()
        res = self.check(self.c["bad"]).json()
        self.assertEqual((res["correct"], res["total"], res["score"], res["passed"]), (2, 4, 50, False))
        self.assertEqual(len(res["wrongQuestionIds"]), 2)
        self.assertIsNone(res["answerKey"])                    # o'tolmaganga kalit yo'q
        self.assertEqual(self.status_of("quiz"), "current")
        self.assertEqual(self.status_of("task"), "locked")
        res = self.check(self.c["good"]).json()
        self.assertEqual((res["score"], res["passed"]), (100, True))
        self.assertEqual(res["answerKey"][str(QuizQuestion.objects.get(kind="short").pk)], "B2")
        self.assertEqual(res["enrollment"]["lessons"][1]["status"], "completed")
        self.assertEqual(self.status_of("task"), "current")
        # retake=False — qayta yuborsa oldingi natija
        again = self.check(self.c["bad"]).json()
        self.assertEqual((again["score"], again["submittedAt"]), (100, res["submittedAt"]))
        last = self.client.get(f"{self.base}/lessons/{self.c['quiz'].pk}/check").json()["lastResult"]
        self.assertTrue(last["passed"])

    def test_otish_bali_ozgaruvchan_va_retake(self):
        self.watch()
        quiz = self.c["quiz_obj"]
        quiz.pass_score, quiz.retake = 50, True
        quiz.save()
        self.assertTrue(self.check(self.c["bad"]).json()["passed"])
        self.assertEqual(self.check(self.c["good"]).json()["score"], 100)     # retake — yangi natija


class TaskTests(Base):
    def setUp(self):
        super().setUp()
        self.watch()
        self.check(self.c["good"])

    def test_yuborish_va_ekspert_bahosi(self):
        a, b = self.c["parts"]
        material = self.client.get(f"{self.base}/lessons/{self.c['task'].pk}/material").content.decode()
        self.assertNotIn("C1\"", material.split("levels")[0])           # ekspert bahosi materialda yo'q
        self.assertIsNone(self.client.get(f"{self.base}/lessons/{self.c['task'].pk}/submission").json())
        res = self.send_task(comments={str(a.pk): "Ravon, lekin xatolar bor"}, text="Asoslash")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()["submission"]
        self.assertEqual(body["ratings"], {str(a.pk): "B1", str(b.pk): "C1"})
        self.assertEqual(body["expertRatings"], {str(a.pk): "B2", str(b.pk): "C1"})
        self.assertEqual(body["difference"], {str(a.pk): -1, str(b.pk): 0})
        self.assertEqual((body["status"], body["text"], body["comments"]),
                         ("submitted", "Asoslash", {str(a.pk): "Ravon, lekin xatolar bor"}))
        # mentorni kutmaydi (needs_review=True bo'lsa ham)
        self.assertEqual(self.status_of("task"), "completed")

    def test_notogri_va_qayta_yuborish(self):
        a, _ = self.c["parts"]
        res = self.send_task({str(a.pk): "B1"})
        self.assertEqual(res.json()["error"]["details"]["fields"]["ratings"][0][:24], "Har qismga darajani tanl")
        self.assertEqual(self.send_task({str(a.pk): "Z9", "x": "B1"}).status_code, 400)
        self.assertEqual(self.send_task().status_code, 201)
        self.assertEqual(self.send_task().json()["error"]["code"], "ALREADY_SUBMITTED")
        submission = TaskSubmission.objects.get()
        reviewer = User.objects.create_superuser(phone="998930000077", password=PASSWORD)
        with self.assertRaises(ValueError):
            assessments.review_task(submission, reviewer, accept=False)
        assessments.review_task(submission, reviewer, accept=False, comment="Qayta eshiting")
        body = self.client.get(f"{self.base}/lessons/{self.c['task'].pk}/submission").json()
        self.assertEqual((body["status"], body["mentorComment"]), ("returned", "Qayta eshiting"))
        self.assertEqual(self.status_of("task"), "completed")            # qaytarilgani zanjirni yopmaydi
        self.assertEqual(self.send_task().status_code, 201)
        submission.refresh_from_db()
        self.assertEqual(submission.status, TaskStatus.SUBMITTED)


class ExamTests(Base):
    def test_bolim_tugamaguncha_yopiq(self):
        access = self.client.get(f"{self.quiz_url}/access").json()
        self.assertEqual((access["allowed"], access["reason"]), (False, "exam_locked"))
        self.assertEqual(self.start().json()["error"]["code"], "EXAM_LOCKED")
        self.assertEqual(self.client.get(f"{self.base}/quizzes/abc").status_code, 404)

    def test_urinish_oqimi(self):
        self.finish_module()
        quiz = self.client.get(self.quiz_url).json()
        self.assertEqual((quiz["kind"], quiz["questions"], quiz["timeLimit"], quiz["attemptsAllowed"],
                          quiz["status"]), ("exam", [], 60, 2, "available"))
        self.assertIsNone(self.client.get(f"{self.quiz_url}/attempt").json())
        attempt = self.start().json()
        self.assertEqual(len(attempt["questions"]), 3)
        self.assertNotIn("isCorrect", str(attempt))
        self.assertGreater(attempt["deadline"], timezone.now().timestamp() * 1000)
        self.assertEqual(self.start().json()["id"], attempt["id"])               # qayta — o'sha urinish
        self.assertEqual(self.client.get(f"{self.quiz_url}/attempt").json()["id"], attempt["id"])
        self.assertEqual(len(self.client.get(self.quiz_url).json()["questions"]), 3)

        first = attempt["questions"][0]
        yes = ExamOption.objects.get(question_id=first["id"], is_correct=True)
        no = ExamOption.objects.get(question_id=first["id"], is_correct=False)
        url = f"/api/v1/attempts/{attempt['id']}/answers/{first['id']}"
        self.assertEqual(self.client.put(url, {"optionId": str(no.pk)}, format="json").status_code, 200)
        res = self.client.put(url, {"optionId": str(yes.pk)}, format="json")       # no_return
        self.assertEqual(res.json()["error"]["code"], "ANSWER_LOCKED")
        second_url = f"/api/v1/attempts/{attempt['id']}/answers/{attempt['questions'][1]['id']}"
        # 1-savolning varianti 2-savolga — begona
        self.assertEqual(self.client.put(second_url, {"optionId": str(yes.pk)}, format="json").status_code, 400)
        outside = f"/api/v1/attempts/{attempt['id']}/answers/{self.c['exam'].pk}"
        self.assertEqual(self.client.put(outside, {"optionId": str(yes.pk)}, format="json").status_code, 404)
        self.assertEqual(client_for(make_candidate(phone="998901117777", pinfl="30101900007777"))
                         .put(url, {"optionId": str(no.pk)}, format="json").status_code, 404)

    def test_otsa_keyingi_bolim_ochiladi(self):
        self.finish_module()
        result = self.take(correct=True)
        self.assertEqual((result["passed"], result["score"], result["wrongQuestionIds"]), (True, 100, []))
        self.assertEqual(result["nextLessonId"], str(self.c["after"].pk))
        body, statuses = self.statuses()
        self.assertEqual(body["exams"][0]["status"], "passed")
        self.assertEqual(statuses[str(self.c["after"].pk)], "current")
        self.assertEqual(self.client.get(f"{self.quiz_url}/access").json()["reason"], "exam_passed")
        self.assertEqual(self.client.get(f"{self.quiz_url}/result").json()["score"], 100)
        # kursni tugatish
        self.client.post(f"{self.base}/lessons/{self.c['after'].pk}/complete")
        self.assertEqual(self.statuses()[0]["status"], "completed")

    def test_urinishlar_tugasa_qayta_korish_sikli(self):
        self.finish_module()
        first = self.take(correct=False)
        self.assertEqual((first["passed"], first["attemptsLeft"], first["reviewRequired"]), (False, 1, False))
        self.assertEqual(len(first["wrongQuestionIds"]), 3)
        second = self.take(correct=False)
        self.assertEqual((second["attemptsLeft"], second["reviewRequired"], second["courseSuspended"]),
                         (0, True, False))
        body, statuses = self.statuses()
        self.assertEqual(body["exams"][0]["status"], "review")
        # video noldan; kichik test va topshiriq saqlanadi; dars yopilmaydi
        self.assertEqual(statuses[str(self.c["video"].pk)], "current")
        self.assertEqual(LessonProgress.objects.get(lesson=self.c["video"]).watched_seconds, 0)
        self.assertEqual(statuses[str(self.c["quiz"].pk)], "completed")
        self.assertEqual(statuses[str(self.c["task"].pk)], "completed")
        access = self.client.get(f"{self.quiz_url}/access").json()
        self.assertEqual(access["reason"], "review_required")
        self.assertEqual(self.start().json()["error"]["code"], "REVIEW_REQUIRED")
        # qayta ko'rdi → yangi sikl, yana 2 urinish
        self.watch()
        quiz = self.client.get(self.quiz_url).json()
        self.assertEqual((quiz["status"], quiz["cycle"], quiz["attemptsLeft"]), ("available", 2, 2))
        attempt = self.start().json()
        self.assertEqual(attempt["cycle"], 2)
        self.answer_all(attempt, correct=True)
        result = self.client.post(f"/api/v1/attempts/{attempt['id']}/submit").json()
        self.assertTrue(result["passed"])

    def test_vaqt_tugasa_server_yopadi(self):
        self.finish_module()
        attempt = self.start().json()
        ExamAttempt.objects.filter(pk=attempt["id"]).update(deadline=timezone.now() - timedelta(minutes=5))
        option = ExamOption.objects.filter(question_id=attempt["questions"][0]["id"]).first()
        res = self.client.put(f"/api/v1/attempts/{attempt['id']}/answers/{attempt['questions'][0]['id']}",
                              {"optionId": str(option.pk)}, format="json")
        self.assertEqual(res.json()["error"]["code"], "ATTEMPT_CLOSED")
        closed = ExamAttempt.objects.get(pk=attempt["id"])
        self.assertTrue(closed.auto_submitted)
        self.assertEqual(closed.score, 0)
        # o'qishda ham yopiladi
        second = self.start().json()
        ExamAttempt.objects.filter(pk=second["id"]).update(deadline=timezone.now() - timedelta(minutes=5))
        self.assertEqual(self.statuses()[0]["exams"][0]["status"], "review")
        # topshirish qayta bosilsa — o'sha natija
        again = self.client.post(f"/api/v1/attempts/{second['id']}/submit").json()
        self.assertTrue(again["autoSubmitted"])

    def test_guruh_tugasa_otolmadingiz(self):
        self.finish_module()
        self.take(correct=False)
        self.group.starts_on, self.group.ends_on = date.today() - timedelta(days=60), date.today() - timedelta(days=1)
        self.group.save()
        body, _ = self.statuses()
        self.assertEqual((body["status"], body["exams"][0]["status"]), ("suspended", "failed"))
        self.assertEqual(self.client.get(f"{self.quiz_url}/access").json()["reason"], "course_ended")
        self.assertTrue(self.client.get(f"{self.quiz_url}/result").json()["courseSuspended"])
        # materiallar ochiq qoladi
        self.assertEqual(self.client.get(f"{self.base}/lessons/{self.c['video'].pk}/material").status_code, 200)

    def test_oxirgi_urinish_guruh_tugaganda_nollamaydi(self):
        self.finish_module()
        self.take(correct=False)
        attempt = self.start().json()
        self.group.starts_on, self.group.ends_on = date.today() - timedelta(days=60), date.today() - timedelta(days=1)
        self.group.save()
        self.answer_all(attempt, correct=False)
        self.client.post(f"/api/v1/attempts/{attempt['id']}/submit")
        self.assertEqual(LessonProgress.objects.get(lesson=self.c["video"]).watched_seconds, 100)


class AdminTests(Base):
    def test_sahifalar_va_tekshiruv(self):
        self.finish_module()
        self.take(correct=True)
        admin_user = User.objects.create_superuser(phone="998930000088", password=PASSWORD)
        self.client.force_login(admin_user)
        submission = TaskSubmission.objects.get()
        attempt = ExamAttempt.objects.get()
        for url in ("/admin/learning/tasksubmission/", f"/admin/learning/tasksubmission/{submission.pk}/change/",
                    "/admin/learning/examattempt/", f"/admin/learning/examattempt/{attempt.pk}/change/",
                    "/admin/learning/quizsubmission/", f"/admin/learning/enrollment/{self.enrollment.pk}/change/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        url = f"/admin/learning/tasksubmission/{submission.pk}/change/"
        inline = {"answers-TOTAL_FORMS": 0, "answers-INITIAL_FORMS": 0}
        res = self.client.post(url, {"decision": "return", "mentor_comment": "", **inline})
        self.assertEqual(res.status_code, 200)                            # izohsiz qaytarib bo'lmaydi
        self.assertContains(res, "Qaytarishda izoh yozing")
        res = self.client.post(url, {"decision": "return", "mentor_comment": "Qayta eshiting", **inline})
        self.assertEqual(res.status_code, 302)
        submission.refresh_from_db()
        self.assertEqual((submission.status, submission.reviewed_by), (TaskStatus.RETURNED, admin_user))
        self.client.post("/admin/learning/tasksubmission/", {"action": "accept_selected",
                                                              "_selected_action": [str(submission.pk)]})
        submission.refresh_from_db()
        self.assertEqual(submission.status, TaskStatus.ACCEPTED)
