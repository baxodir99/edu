"""Dizayn bo'yicha qo'shimchalar (9a): tablar sonlari, ariza qisqa raqami, guruh ko'rsatkichlari va Excel,
qatnashuv → "o'tkazildi", talaba amallari (SMS, guruhni almashtirish, qo'shimcha urinish), faollik,
bosh sahifa."""
import io
from datetime import date, timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import timezone

from apps.admissions.models import Application
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import client_for, make_candidate, make_staff
from apps.courses.models import Course, LessonType
from apps.courses.tests.factories import make_course
from apps.learning.models import (
    ActivityDay, Attendance, Enrollment, ExamAttempt, ExamGrant, QuizSubmission, TaskSubmission,
)
from apps.learning.services import progress
from apps.payments.models import Invoice, InvoiceStatus
from apps.staff.models import AuditLog, Role, RolePermission

from .test_api import Base
from .test_auth import API, admin_client


class CountsAndShortIdTests(Base):
    def test_ariza_tablari_va_qisqa_raqam(self):
        app = Application.objects.create(candidate=make_candidate("998901112255", "30101900000033"), group=self.group)
        body = self.as_super.get(f"{API}/applications?status=approved").json()
        self.assertEqual((body["total"], body["counts"]), (0, {"pending": 1, "approved": 0, "rejected": 0}))
        item = self.as_super.get(f"{API}/applications").json()["items"][0]
        self.assertEqual(item["shortId"], str(app.pk)[:8])
        found = self.as_super.get(f"{API}/applications?q={str(app.pk)[:6]}").json()
        self.assertEqual([i["id"] for i in found["items"]], [str(app.pk)])

    def test_topshiriq_va_talaba_tablari(self):
        lesson = self.course.modules.first().lessons.get(type=LessonType.TASK)
        TaskSubmission.objects.create(enrollment=self.enrollment, lesson=lesson, submitted_at=timezone.now())
        body = self.as_mentor.get(f"{API}/tasks?status=accepted").json()
        self.assertEqual(body["counts"], {"submitted": 1, "accepted": 0, "returned": 0})
        body = self.as_super.get(f"{API}/candidates?q=30101900000017").json()     # JShShIR bilan
        self.assertEqual((body["total"], body["counts"]["active"]), (1, 1))
        self.assertIsNone(body["items"][0]["lastActivityAt"])
        self.assertEqual(body["items"][0]["currentExam"]["status"], "locked")


class GroupMatrixTests(Base):
    def test_korsatkichlar_kataklar_ortda_qolgan(self):
        quiz = self.course.modules.first().lessons.get(type=LessonType.QUIZ)
        QuizSubmission.objects.create(enrollment=self.enrollment, lesson=quiz, correct=4, total=5, score=80,
                                      passed=True)
        session = self.group.live_sessions.get()
        session.held_at = timezone.now()
        session.save()
        body = self.as_mentor.get(f"{API}/groups/{self.group.pk}/progress").json()
        self.assertEqual(body["stats"]["candidates"], 1)
        self.assertEqual((body["stats"]["lagging"], body["rows"][0]["lagging"]), (1, True))  # darslar tugamagan
        cells = {cell["lessonId"]: cell for cell in body["rows"][0]["cells"]}
        self.assertEqual(cells[str(quiz.pk)]["score"], 80)
        self.assertIsNone(cells[str(self.live_lesson.pk)]["attended"])

    def test_excel(self):
        from openpyxl import load_workbook

        response = self.as_mentor.get(f"{API}/groups/{self.group.pk}/progress/export")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(sheet["A1"].value, "Talaba")
        self.assertEqual(sheet["B2"].value, self.candidate.phone)
        self.assertEqual(admin_client(self.stranger).get(f"{API}/groups/{self.group.pk}/progress/export")
                         .status_code, 404)


class AttendanceHeldTests(Base):
    def test_qatnashuv_saqlansa_dars_otkazildi(self):
        session = self.group.live_sessions.get()
        url = f"{API}/live-sessions/{session.pk}/attendance"
        body = self.as_mentor.put(url, [{"candidateId": str(self.enrollment.pk), "attended": True}],
                                  format="json").json()
        self.assertTrue(body["held"])
        self.assertTrue(AuditLog.objects.filter(action="live.held").exists())


class CandidateActionTests(Base):
    def setUp(self):
        super().setUp()
        role = Role.objects.create(name="Talabalar bilan ishlovchi")
        for action in ("view", "update"):
            RolePermission.objects.create(role=role, resource="candidates", action=action)
        self.helper = admin_client(make_staff(phone="998935550007", role=role))

    def test_sms_faqat_rol_bilan(self):
        payload = {"candidateIds": [str(self.enrollment.pk)], "text": "Ertaga soat 18:00 da Zoom dars."}
        self.assertEqual(self.as_mentor.post(f"{API}/candidates/sms", payload, format="json").status_code, 403)
        body = self.helper.post(f"{API}/candidates/sms", payload, format="json").json()
        self.assertEqual(body, {"sent": 1, "failed": []})
        self.assertEqual(AuditLog.objects.get(action="candidate.sms").meta["text"], payload["text"])
        bad = self.helper.post(f"{API}/candidates/sms", {**payload, "candidateIds": [str(self.group.pk)]},
                               format="json")
        self.assertEqual(bad.status_code, 422)

    def test_guruhni_almashtirish(self):
        Application.objects.create(candidate=self.candidate, group=self.group, paid_at=timezone.now())
        url = f"{API}/candidates/{self.enrollment.pk}/move"
        body = self.helper.post(url, {"groupId": str(self.other.pk)}, format="json").json()
        self.assertEqual(body["group"]["id"], str(self.other.pk))
        self.assertEqual(Application.objects.get(candidate=self.candidate).group, self.other)
        # endi eski mentor ko'rmaydi, yangisi ko'radi
        self.assertEqual(self.as_mentor.get(f"{API}/candidates/{self.enrollment.pk}").status_code, 404)
        self.assertEqual(admin_client(self.stranger).get(f"{API}/candidates/{self.enrollment.pk}").status_code, 200)

        self.group.capacity = 0
        self.group.save()
        full = self.helper.post(url, {"groupId": str(self.group.pk)}, format="json").json()
        self.assertEqual(full["error"]["code"], "GROUP_FULL")
        alien = make_group(make_course(title="Boshqa kurs"), title="C guruh")
        self.assertEqual(self.helper.post(url, {"groupId": str(alien.pk)}, format="json").json()["error"]["code"],
                         "GROUP_NOT_ALLOWED")

    def test_qoshimcha_urinish_guruh_tugagach(self):
        self.group.starts_on, self.group.ends_on = date.today() - timedelta(days=60), date.today() - timedelta(days=1)
        self.group.save()
        exam = self.course.modules.first().exam
        url = f"{API}/candidates/{self.enrollment.pk}/extra-attempt"
        detail = self.helper.get(f"{API}/candidates/{self.enrollment.pk}").json()
        self.assertEqual(detail["modules"][0]["exam"]["status"], "failed")
        body = self.helper.post(url, {"examId": str(exam.pk), "reason": "Kasal bo'lgan"}, format="json").json()
        self.assertEqual((body["status"], body["extra"]), ("available", 1))
        self.assertEqual(ExamGrant.objects.get().granted_by.phone, "998935550007")
        # talaba testni boshlay oladi
        start = client_for(self.candidate).post(f"/api/v1/courses/{self.course.pk}/quizzes/{exam.pk}/attempts")
        self.assertIn(start.status_code, (200, 201), start.content)

    def test_qoshimcha_urinish_berib_bolmaydigan_holat(self):
        exam = self.course.modules.first().exam
        body = self.helper.post(f"{API}/candidates/{self.enrollment.pk}/extra-attempt", {"examId": str(exam.pk)},
                                format="json").json()
        self.assertEqual((body["error"]["code"], body["error"]["details"]["status"]),
                         ("ATTEMPT_NOT_ALLOWED", "locked"))


def _state(attempts, *, base=3, module_ready=True, ended=False, grants=None):
    exam = SimpleNamespace(attempts=base, module_id=1)
    rows = [SimpleNamespace(submitted_at=timezone.now(), score=10, passed=False, cycle=cycle) for cycle in attempts]
    return progress.exam_state(exam, rows, module_ready, ended, grants)


class ExamGrantStateTests(SimpleTestCase):
    def test_asosiy_tugadi_qoshimcha_bor(self):
        state = _state([1, 1, 1], module_ready=False, grants={1: 1})       # materiallar nollangan bo'lsa ham
        self.assertEqual((state.status, state.attempts_left, state.attempts_allowed), ("available", 1, 4))

    def test_qoshimcha_ham_tugadi(self):
        self.assertEqual(_state([1, 1, 1, 1], module_ready=False, grants={1: 1}).status, "review")

    def test_guruh_tugagan(self):
        self.assertEqual(_state([], ended=True).status, "failed")
        self.assertEqual(_state([], ended=True, grants={1: 1}).status, "available")
        self.assertEqual(_state([1, 1, 1, 1], ended=True, grants={1: 1}).status, "failed")

    def test_yangi_siklga_otmaydi(self):
        state = _state([1, 1, 1], grants={1: 2})        # bo'lim qayta ko'rilgan, lekin qo'shimcha qolgan
        self.assertEqual((state.cycle, state.attempts_left), (1, 2))


class ActivityAndDashboardTests(Base):
    def test_faollik_yoziladi(self):
        self.group.starts_on = date.today() - timedelta(days=1)
        self.group.save()
        client_for(self.candidate).get(f"/api/v1/courses/{self.course.pk}/enrollment")
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.last_activity_at)
        self.assertEqual(ActivityDay.objects.get().day, timezone.localdate())
        client_for(self.candidate).get(f"/api/v1/courses/{self.course.pk}/enrollment")
        self.assertEqual(ActivityDay.objects.count(), 1)                       # kuniga bitta
        activity = self.as_super.get(f"{API}/dashboard").json()["activity"]
        self.assertEqual((len(activity), activity[-1]["active"]), (7, 1))

    def test_bosh_sahifa_bolimlari(self):
        app = Application.objects.create(candidate=self.candidate, group=self.group)
        Invoice.objects.create(application=app, user=self.candidate, amount=600000, status=InvoiceStatus.PAID,
                               paid_at=timezone.now(), expires_at=timezone.now())
        exam = self.course.modules.first().exam
        ExamAttempt.objects.create(enrollment=self.enrollment, exam=exam, started_at=timezone.now(),
                                   deadline=timezone.now(), submitted_at=timezone.now(), score=40, passed=False)
        body = self.as_super.get(f"{API}/dashboard").json()
        self.assertEqual((body["payments"]["monthTotal"], body["payments"]["monthCount"]), (600000, 1))
        self.assertEqual(body["candidates"]["active"], 1)
        self.assertEqual(body["courses"][0]["course"]["title"], Course.objects.get().title)
        self.assertEqual((body["exams"][0]["score"], body["exams"][0]["attempt"]), (40, 1))
        mentor = self.as_mentor.get(f"{API}/dashboard").json()
        self.assertIsNone(mentor["payments"])
        self.assertEqual(mentor["candidates"]["active"], 1)
        self.assertEqual(Attendance.objects.count(), 0)
        self.assertEqual(Enrollment.objects.count(), 1)


class GradeWithGrantTests(Base):
    def test_qoshimcha_urinish_qolsa_materiallar_nollanmaydi(self):
        from apps.learning.models import LessonProgress
        from apps.learning.services import assessments

        module = self.course.modules.first()
        exam = module.exam
        video = module.lessons.get(type=LessonType.ZOOM_VIDEO)
        LessonProgress.objects.create(enrollment=self.enrollment, lesson=video, completed_at=timezone.now(),
                                      watched_seconds=500)
        now = timezone.now()
        for _ in range(exam.attempts - 1):
            ExamAttempt.objects.create(enrollment=self.enrollment, exam=exam, started_at=now, deadline=now,
                                       submitted_at=now, score=0, passed=False)
        ExamGrant.objects.create(enrollment=self.enrollment, exam=exam, cycle=1, extra=1)
        last = ExamAttempt.objects.create(enrollment=self.enrollment, exam=exam, started_at=now,
                                          deadline=now + timedelta(minutes=30), question_ids=[])
        assessments.grade(last)
        self.assertIsNotNone(LessonProgress.objects.get(lesson=video).completed_at)      # 3/4 — hali qoldi
        final = ExamAttempt.objects.create(enrollment=self.enrollment, exam=exam, started_at=now,
                                           deadline=now + timedelta(minutes=30), question_ids=[])
        assessments.grade(final)
        self.assertIsNone(LessonProgress.objects.get(lesson=video).completed_at)         # 4/4 — yangi sikl
