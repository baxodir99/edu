"""Admin API 10d: hisobot (kurslar/guruhlar kesimi, kogorta filtri, ruxsatlar) va Excel."""
import io
from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from apps.admissions.models import Application, ApplicationStatus
from apps.admissions.tests.factories import make_group
from apps.certificates.services import issuing
from apps.common.tests.helpers import CacheClearMixin, make_candidate, make_mentor, make_staff
from apps.courses.models import Exam, Lesson, LessonType
from apps.courses.tests.factories import make_course
from apps.learning.models import Attendance, Enrollment, EnrollmentStatus, ExamAttempt, LiveSession
from apps.payments.models import Invoice, InvoiceStatus
from apps.staff.models import AuditLog

from .test_auth import API, admin_client

URL = f"{API}/reports"


class ReportTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        today, self.seq = date.today(), 0
        self.admin_user = make_staff()
        self.admin = admin_client(self.admin_user)
        self.course = make_course(title="A kurs", order=1)
        live = Lesson.objects.create(module=self.course.modules.first(), type=LessonType.ZOOM, title="Jonli",
                                     order=9, duration_min=90)
        self.running = make_group(self.course, title="A-1", starts_on=today - timedelta(days=10))
        self.upcoming = make_group(self.course, title="A-2")                       # 30 kundan keyin
        self.other = make_course(title="B kurs", order=2)
        self.finished = make_group(self.other, title="B-1", starts_on=today - timedelta(days=100),
                                   ends_on=today - timedelta(days=10))

        active, done, failed = (self.enroll(self.running, status) for status in EnrollmentStatus.values)
        for paid, approved in ((True, True), (True, True), (False, True), (False, False)):
            self.apply(self.running, approved=approved, paid=paid, amount=250_000)
        self.apply(self.running, approved=True, paid=False, amount=250_000, status=InvoiceStatus.PENDING)
        issuing.issue(done, self.admin_user)

        session = LiveSession.objects.get(group=self.running, lesson=live)
        Attendance.objects.create(session=session, enrollment=active, attended=True)
        Attendance.objects.create(session=session, enrollment=done, attended=False)

        module_exam = Exam.objects.get(module__course=self.course)
        final = Exam.objects.create(course=self.course)
        for enrollment, exam, passed, submitted in ((active, module_exam, True, True),
                                                    (done, module_exam, False, True),
                                                    (failed, module_exam, False, True),
                                                    (active, module_exam, False, False),      # ochiq — sanalmaydi
                                                    (done, final, False, True), (done, final, True, True),
                                                    (failed, final, False, True)):
            self.attempt(enrollment, exam, passed, submitted)

        self.enroll(self.finished, EnrollmentStatus.COMPLETED)
        self.apply(self.finished, approved=True, paid=True, amount=300_000)

    def candidate(self):
        self.seq += 1
        return make_candidate(phone=f"99890{self.seq:07d}", pinfl=f"3{self.seq:013d}")

    def enroll(self, group, status):
        return Enrollment.objects.create(user=self.candidate(), course=group.course, group=group, status=status)

    def apply(self, group, approved, paid, amount, status=InvoiceStatus.PAID):
        now = timezone.now()
        application = Application.objects.create(
            candidate=self.candidate(), group=group,
            status=ApplicationStatus.APPROVED if approved else ApplicationStatus.PENDING,
            approved_at=now if approved else None, paid_at=now if paid else None)
        if paid or status == InvoiceStatus.PENDING:
            Invoice.objects.create(application=application, user=application.candidate, amount=amount,
                                   status=status, expires_at=now + timedelta(days=1), paid_at=now if paid else None)

    def attempt(self, enrollment, exam, passed, submitted):
        now = timezone.now()
        ExamAttempt.objects.create(enrollment=enrollment, exam=exam, started_at=now, deadline=now,
                                   submitted_at=now if submitted else None, passed=passed, score=80 if passed else 40)

    def test_kurslar_guruhlar_va_jami(self):
        body = self.admin.get(URL).json()
        self.assertEqual(body["period"], {"from": None, "to": None})
        first = body["courses"][0]
        self.assertEqual(first, {
            "course": {"id": str(self.course.pk), "title": "A kurs"}, "groups": 2,
            "applications": 5, "approved": 4, "enrolled": 3, "active": 1, "completed": 1, "failed": 1,
            "passRate": 50, "certificates": 1, "attendanceRate": 50, "moduleExamPassRate": 33,
            "finalTaken": 2, "finalPassed": 1, "revenue": 500_000,
        })
        self.assertEqual([row["course"]["title"] for row in body["courses"]], ["A kurs", "B kurs"])
        self.assertEqual((body["totals"]["groups"], body["totals"]["enrolled"], body["totals"]["revenue"],
                          body["totals"]["passRate"]), (3, 4, 800_000, 67))
        rows = {row["group"]["title"]: row for row in body["groups"]}
        self.assertEqual([rows[t]["state"] for t in ("A-1", "A-2", "B-1")], ["running", "upcoming", "finished"])
        empty = rows["A-2"]
        self.assertEqual((empty["enrolled"], empty["passRate"], empty["attendanceRate"], empty["revenue"]),
                         (0, None, None, 0))

    def test_filtrlar(self):
        today = date.today()
        recent = self.admin.get(URL, {"from": str(today - timedelta(days=20))}).json()
        self.assertEqual([row["group"]["title"] for row in recent["groups"]], ["A-1", "A-2"])
        self.assertEqual(recent["period"], {"from": str(today - timedelta(days=20)), "to": None})
        old = self.admin.get(URL, {"to": str(today - timedelta(days=20))}).json()
        self.assertEqual(([row["group"]["title"] for row in old["groups"]], old["totals"]["revenue"]),
                         (["B-1"], 300_000))
        by_course = self.admin.get(URL, {"courseId": str(self.other.pk)}).json()
        self.assertEqual(len(by_course["courses"]), 1)
        self.assertEqual(self.admin.get(URL, {"courseId": "x"}).json()["totals"]["groups"], 0)
        res = self.admin.get(URL, {"from": "2026-13-01"})
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (400, "VALIDATION_ERROR"))
        self.assertEqual(self.admin.get(URL, {"from": "2026-12-10", "to": "2026-12-01"}).status_code, 400)

    def test_ruxsatlar(self):
        finance = admin_client(make_staff(phone="998935550020", role="Moliyachi")).get(URL).json()
        self.assertEqual((finance["totals"]["groups"], finance["totals"]["revenue"],
                          finance["totals"]["applications"]), (3, 800_000, 6))
        moderator = admin_client(make_staff(phone="998935550021", role="Moderator")).get(URL).json()
        self.assertEqual((moderator["totals"]["revenue"], moderator["totals"]["applications"]), (None, 6))
        mentor = admin_client(make_mentor(phone="998935550022", groups=[self.running])).get(URL).json()
        self.assertEqual([row["group"]["title"] for row in mentor["groups"]], ["A-1"])
        self.assertEqual((mentor["totals"]["applications"], mentor["totals"]["revenue"]), (None, None))
        editor = admin_client(make_staff(phone="998935550023", role="Kontent menejeri"))
        self.assertEqual(editor.get(URL).status_code, 403)
        self.assertEqual(editor.get(f"{URL}/export").status_code, 403)

    def test_excel(self):
        res = self.admin.get(f"{URL}/export")
        self.assertEqual(res.status_code, 200)
        self.assertIn("hisobot.xlsx", res["Content-Disposition"])
        book = load_workbook(io.BytesIO(res.content))
        self.assertEqual(book.sheetnames, ["Kurslar", "Guruhlar"])
        courses = list(book["Kurslar"].values)
        self.assertEqual(courses[1][:4], ("A kurs", 2, 5, 4))
        self.assertEqual(courses[-1][:2], ("Jami", 3))
        self.assertEqual(courses[-1][-1], 800_000)
        groups = list(book["Guruhlar"].values)
        self.assertEqual([row[1] for row in groups[1:]], ["A-1", "A-2", "B-1"])
        self.assertEqual(groups[2][4], "Boshlanmagan")
        self.assertTrue(AuditLog.objects.filter(action="report.export").exists())
