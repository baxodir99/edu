"""Admin API (9a): rollar (hamma guruh) va mentorlik (o'z guruhlari), arizalar, guruhlar, talabalar,
topshiriq tekshiruvi, jonli dars va qatnashuv, jurnal."""
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils import timezone

from apps.admissions.models import Application
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import CacheClearMixin, make_candidate, make_mentor, make_staff
from apps.courses.models import AssignmentPart, LessonType
from apps.courses.tests.factories import make_course
from apps.learning.models import Attendance, Enrollment, TaskAnswer, TaskStatus, TaskSubmission
from apps.learning.tests.test_live import add_live
from apps.payments.models import Invoice
from apps.staff.models import AuditLog, Role, RolePermission
from apps.staff.services.access import MENTOR_PERMISSIONS

from .test_auth import API, admin_client


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.course = make_course()
        self.live_lesson = add_live(self.course.modules.first())
        self.group = make_group(self.course, title="A guruh", starts_on=date.today() - timedelta(days=3))
        self.other = make_group(self.course, title="B guruh", starts_on=date.today() - timedelta(days=3))
        self.mentor = make_mentor(phone="998935550001", groups=[self.group])
        self.stranger = make_mentor(phone="998935550002", groups=[self.other])
        self.super = make_staff(phone="998935559999")
        self.candidate = make_candidate()
        self.enrollment = Enrollment.objects.create(user=self.candidate, course=self.course, group=self.group)
        self.as_super, self.as_mentor = admin_client(self.super), admin_client(self.mentor)


class PermissionTests(Base):
    def test_rolsiz_va_guruhsiz_xodim_hech_narsani_ko_rmaydi(self):
        client = admin_client(make_staff(phone="998935550003", role=None))
        self.assertEqual(client.get(f"{API}/me").json()["permissions"], [])
        for url in ("applications", "groups", "candidates", "tasks", "live-sessions", "audit"):
            self.assertEqual(client.get(f"{API}/{url}").status_code, 403, url)
        self.assertEqual(set(client.get(f"{API}/dashboard").json().values()), {None})

    def test_mentor_faqat_oz_guruhini_koradi(self):
        groups = self.as_mentor.get(f"{API}/groups").json()
        self.assertEqual([g["title"] for g in groups["items"]], ["A guruh"])
        self.assertEqual(self.as_mentor.get(f"{API}/groups/{self.other.pk}").status_code, 404)
        self.assertEqual(self.as_mentor.get(f"{API}/applications").status_code, 403)     # ruxsat yo'q
        me = self.as_mentor.get(f"{API}/me").json()
        self.assertEqual((me["role"], me["mentorGroupIds"]), (None, [str(self.group.pk)]))
        self.assertEqual(me["permissions"], sorted(MENTOR_PERMISSIONS))
        self.assertEqual(len(admin_client(self.stranger).get(f"{API}/candidates").json()["items"]), 0)

    def test_super_admin_hammasini_koradi(self):
        self.assertEqual(self.as_super.get(f"{API}/groups").json()["total"], 2)
        self.assertEqual(len(self.as_super.get(f"{API}/me").json()["permissions"]), 44)

    def test_rol_ruxsati_hamma_guruhga(self):
        """Adminga yordamchi: rolida "guruhlar" va "talabalar"ni ko'rish — hamma guruh, lekin o'zgartirmaydi."""
        role = Role.objects.create(name="Nazoratchi")
        for resource in ("groups", "candidates"):
            RolePermission.objects.create(role=role, resource=resource, action="view")
        client = admin_client(make_staff(phone="998935550005", role=role))
        self.assertEqual(client.get(f"{API}/groups").json()["total"], 2)
        self.assertEqual(client.get(f"{API}/groups/{self.other.pk}/candidates").status_code, 200)
        self.assertEqual(client.patch(f"{API}/groups/{self.group.pk}", {"capacity": 5}, format="json").status_code, 403)
        self.assertEqual(client.get(f"{API}/tasks").status_code, 403)
        self.assertEqual(client.get(f"{API}/me").json()["mentorGroupIds"], [])

    def test_rol_va_mentorlik_birga(self):
        """Rolda guruhlarni ko'rish (hamma), jonli darsni o'zgartirish esa faqat mentor bo'lgan guruhda."""
        role = Role.objects.create(name="Kuzatuvchi")
        RolePermission.objects.create(role=role, resource="live", action="view")
        self.mentor.role = role
        self.mentor.save()
        self.assertEqual(self.as_mentor.get(f"{API}/live-sessions").json()["total"], 2)
        other_session = self.other.live_sessions.get()
        own_session = self.group.live_sessions.get()
        self.assertEqual(self.as_mentor.post(f"{API}/live-sessions/{other_session.pk}/held").status_code, 404)
        self.assertEqual(self.as_mentor.post(f"{API}/live-sessions/{own_session.pk}/held").status_code, 200)

    def test_mentorlikdan_olinsa_korinmaydi(self):
        self.group.mentors.remove(self.mentor)
        self.assertEqual(self.as_mentor.get(f"{API}/groups").status_code, 403)
        self.assertEqual(self.as_mentor.get(f"{API}/me").json()["permissions"], [])

    def test_matritsa_rol_ozgarsa(self):
        role = Role.objects.create(name="Qabul bo'limi")
        RolePermission.objects.create(role=role, resource="applications", action="view")
        client = admin_client(make_staff(phone="998935550004", role=role))
        self.assertEqual(client.get(f"{API}/applications").status_code, 200)
        app = Application.objects.create(candidate=make_candidate("998901112244", "30101900000025"),
                                         group=self.group)
        self.assertEqual(client.post(f"{API}/applications/{app.pk}/approve").status_code, 403)   # update yo'q

    def test_mentor_guruh_sozlamasini_ozgartira_olmaydi(self):
        response = self.as_mentor.patch(f"{API}/groups/{self.group.pk}", {"capacity": 5}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_notogri_id(self):
        self.assertEqual(self.as_super.get(f"{API}/groups/abc").status_code, 404)
        self.assertEqual(self.as_super.get(f"{API}/candidates?groupId=abc").json()["total"], 0)


class ApplicationTests(Base):
    def setUp(self):
        super().setUp()
        self.applicant = make_candidate("998901112255", "30101900000033")
        self.app = Application.objects.create(candidate=self.applicant, group=self.group)

    def test_royxat_va_filtr(self):
        body = self.as_super.get(f"{API}/applications?status=pending&q=998901112255").json()
        self.assertEqual(body["total"], 1)
        item = body["items"][0]
        self.assertEqual((item["candidate"]["pinfl"], item["group"]["title"], item["invoice"]),
                         ("30101900000033", "A guruh", None))
        self.assertEqual(self.as_super.get(f"{API}/applications?status=approved").json()["total"], 0)

    def test_tasdiqlash_invoice_va_jurnal(self):
        body = self.as_super.post(f"{API}/applications/{self.app.pk}/approve").json()
        self.assertEqual(body["status"], "approved")
        self.assertEqual(body["invoice"]["amount"], self.course.price)
        self.assertTrue(Invoice.objects.filter(application=self.app).exists())
        log = AuditLog.objects.get(action="application.approve")
        self.assertEqual((log.actor, log.target_id), (self.super, str(self.app.pk)))
        again = self.as_super.post(f"{API}/applications/{self.app.pk}/approve")
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (422, "APPLICATION_NOT_ALLOWED"))

    def test_rad_etish_sabab_bilan(self):
        self.assertEqual(self.as_super.post(f"{API}/applications/{self.app.pk}/reject", {}, format="json")
                         .status_code, 400)
        body = self.as_super.post(f"{API}/applications/{self.app.pk}/reject", {"reason": "Hujjat yetarli emas"},
                                  format="json").json()
        self.assertEqual((body["status"], body["rejectReason"]), ("rejected", "Hujjat yetarli emas"))

    def test_sertifikat_fayli(self):
        self.assertEqual(self.as_super.get(f"{API}/applications/{self.app.pk}/certificate").status_code, 404)
        self.app.language_certificate.save("sert.pdf", ContentFile(b"%PDF-1.4 sinov"))
        response = self.as_super.get(f"{API}/applications/{self.app.pk}/certificate")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 sinov")


class GroupTests(Base):
    def test_guruh_ochish(self):
        now = timezone.now()
        payload = {"courseId": str(self.course.pk), "title": "Yangi guruh", "startsOn": "2027-09-01",
                   "endsOn": "2027-10-30", "capacity": 200, "admissionOpensAt": now.isoformat(),
                   "admissionClosesAt": (now + timedelta(days=20)).isoformat(), "isPublished": True,
                   "mentorIds": [str(self.mentor.pk)]}
        response = self.as_super.post(f"{API}/groups", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual((body["state"], [m["id"] for m in body["mentors"]]), ("upcoming", [str(self.mentor.pk)]))
        self.assertEqual(self.as_mentor.get(f"{API}/groups").json()["total"], 2)   # endi u ham ko'radi
        from apps.learning.models import LiveSession
        self.assertTrue(LiveSession.objects.filter(group_id=body["id"], lesson=self.live_lesson).exists())

        bad = self.as_super.post(f"{API}/groups", {**payload, "endsOn": "2027-08-01"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("endsOn", bad.json()["error"]["details"]["fields"])

    def test_ozgartirish_va_jurnal(self):
        response = self.as_super.patch(f"{API}/groups/{self.group.pk}", {"capacity": 250}, format="json")
        self.assertEqual((response.json()["capacity"], response.json()["smsSent"]), (250, 0))
        self.assertTrue(AuditLog.objects.filter(action="group.update", target_id=str(self.group.pk)).exists())

    def test_talabalar_va_progress_matritsasi(self):
        students = self.as_mentor.get(f"{API}/groups/{self.group.pk}/candidates").json()["items"]
        self.assertEqual(len(students), 1)
        self.assertEqual((students[0]["id"], students[0]["lessonsTotal"], students[0]["progress"]),
                         (str(self.enrollment.pk), 5, 0))
        self.assertEqual(students[0]["currentLesson"]["title"], "Kirish")
        matrix = self.as_mentor.get(f"{API}/groups/{self.group.pk}/progress").json()
        self.assertEqual(len(matrix["lessons"]), 5)
        self.assertEqual([c["state"] for c in matrix["rows"][0]["cells"]][:2], ["current", "locked"])
        first = self.course.modules.first()
        only = self.as_mentor.get(f"{API}/groups/{self.group.pk}/progress?moduleId={first.pk}").json()
        self.assertEqual((len(only["lessons"]), len(only["rows"][0]["exams"])), (4, 1))
        empty = self.as_super.get(f"{API}/groups/{self.other.pk}/progress").json()
        self.assertEqual((len(empty["lessons"]), empty["rows"]), (5, []))


class CandidateTests(Base):
    def test_royxat_va_tafsilot(self):
        items = self.as_mentor.get(f"{API}/candidates").json()["items"]
        self.assertEqual([i["candidate"]["phone"] for i in items], [self.candidate.phone])
        body = self.as_mentor.get(f"{API}/candidates/{self.enrollment.pk}").json()
        self.assertEqual([m["order"] for m in body["modules"]], [1, 2])
        self.assertEqual(body["modules"][0]["exam"]["status"], "locked")
        for part in ("tasks", "exams", "quizzes", "attendance"):
            self.assertEqual(self.as_mentor.get(f"{API}/candidates/{self.enrollment.pk}/{part}").status_code, 200)
        self.assertEqual(admin_client(self.stranger).get(f"{API}/candidates/{self.enrollment.pk}").status_code, 404)


class TaskTests(Base):
    def setUp(self):
        super().setUp()
        lesson = self.course.modules.first().lessons.get(type=LessonType.TASK)
        part = AssignmentPart.objects.get(assignment__lesson=lesson)
        self.submission = TaskSubmission.objects.create(enrollment=self.enrollment, lesson=lesson,
                                                        submitted_at=timezone.now(), text="Asoslash")
        TaskAnswer.objects.create(submission=self.submission, part=part, level="B1", comment="Izoh")

    def test_navbat_va_tafsilot(self):
        queue = self.as_mentor.get(f"{API}/tasks?status=submitted").json()
        self.assertEqual(queue["total"], 1)
        detail = self.as_mentor.get(f"{API}/tasks/{self.submission.pk}").json()
        part = detail["parts"][0]
        self.assertEqual((part["level"], part["expertLevel"], part["difference"]), ("B1", "B2", -1))
        self.assertEqual(admin_client(self.stranger).get(f"{API}/tasks/{self.submission.pk}").status_code, 404)

    def test_qaytarish_izoh_bilan_qabul(self):
        url = f"{API}/tasks/{self.submission.pk}"
        self.assertEqual(self.as_mentor.post(f"{url}/return", {}, format="json").status_code, 400)
        body = self.as_mentor.post(f"{url}/return", {"comment": "2-qismni qayta ko'ring"}, format="json").json()
        self.assertEqual((body["status"], body["reviewedBy"]["id"]), (TaskStatus.RETURNED, str(self.mentor.pk)))
        body = self.as_mentor.post(f"{url}/accept", {}, format="json").json()
        self.assertEqual(body["status"], TaskStatus.ACCEPTED)
        self.assertEqual(AuditLog.objects.filter(action__startswith="task.").count(), 2)
        self.assertEqual(self.as_mentor.get(f"{API}/dashboard").json()["tasks"]["toReview"], 0)


class LiveTests(Base):
    def setUp(self):
        super().setUp()
        self.session = self.group.live_sessions.get()

    def test_havola_otkazildi_va_dashboard(self):
        url = f"{API}/live-sessions/{self.session.pk}"
        starts = (timezone.now() + timedelta(hours=2)).isoformat()
        body = self.as_mentor.patch(url, {"startsAt": starts, "joinUrl": "https://zoom.us/j/1"}, format="json").json()
        self.assertEqual(body["joinUrl"], "https://zoom.us/j/1")
        dash = self.as_mentor.get(f"{API}/dashboard").json()
        self.assertEqual([s["id"] for s in dash["live"]["upcoming"]], [str(self.session.pk)])
        self.assertIsNone(dash["applications"])
        self.assertTrue(self.as_mentor.post(f"{url}/held").json()["held"])
        self.assertFalse(self.as_mentor.delete(f"{url}/held").json()["held"])
        self.assertEqual(list(AuditLog.objects.filter(action__startswith="live.").order_by("created_at")
                              .values_list("action", flat=True)), ["live.update", "live.held", "live.unheld"])
        self.assertEqual(admin_client(self.stranger).post(f"{url}/held").status_code, 404)
        self.assertEqual(self.as_mentor.get(f"{API}/live-sessions?held=false").json()["total"], 1)

    def test_qatnashuv(self):
        url = f"{API}/live-sessions/{self.session.pk}/attendance"
        self.assertEqual(self.as_mentor.get(url).json()["items"][0]["attended"], None)
        marks = [{"candidateId": str(self.enrollment.pk), "attended": True, "minutes": 80}]
        body = self.as_mentor.put(url, marks, format="json").json()
        self.assertEqual((body["items"][0]["attended"], body["items"][0]["minutes"]), (True, 80))
        self.as_mentor.put(url, [{"candidateId": str(self.enrollment.pk), "attended": False}], format="json")
        mark = Attendance.objects.get()
        self.assertEqual((mark.attended, mark.minutes, mark.marked_by), (False, None, self.mentor))

        stranger = Enrollment.objects.create(user=make_candidate("998901112266", "30101900000041"),
                                             course=self.course, group=self.other)
        bad = self.as_mentor.put(url, [{"candidateId": str(stranger.pk), "attended": True}], format="json")
        self.assertEqual(bad.json()["error"]["code"], "NOT_IN_GROUP")
        history = self.as_mentor.get(f"{API}/candidates/{self.enrollment.pk}/attendance").json()["items"]
        self.assertEqual(history[0]["attended"], False)


class AuditTests(Base):
    def test_jurnal_faqat_staff_ruxsati_bilan(self):
        self.as_super.patch(f"{API}/groups/{self.group.pk}", {"title": "A guruh (yangi)"}, format="json")
        items = self.as_super.get(f"{API}/audit?action=group").json()["items"]
        self.assertEqual(items[0]["actor"]["id"], str(self.super.pk))
        self.assertEqual(items[0]["meta"], {"fields": ["title"]})
        self.assertEqual(self.as_mentor.get(f"{API}/audit").status_code, 403)


class TechnicalAdminTests(Base):
    def test_unfold_sahifalari(self):
        from apps.accounts.models import User
        from apps.common.tests.helpers import PASSWORD

        admin = User.objects.create_superuser(phone="998930000009", password=PASSWORD)
        self.client.force_login(admin)
        locked = Role.objects.get(locked=True)
        Attendance.objects.create(session=self.group.live_sessions.get(), enrollment=self.enrollment, attended=True)
        AuditLog.objects.create(actor=admin, action="test", summary="Sinov")
        for url in ("/admin/staff/role/", f"/admin/staff/role/{locked.pk}/change/", "/admin/staff/auditlog/",
                    "/admin/staff/emailcode/", "/admin/learning/examgrant/",
                    f"/admin/learning/livesession/{self.group.live_sessions.get().pk}/change/",
                    f"/admin/accounts/user/{self.mentor.pk}/change/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        # super admin rolini o'chirib bo'lmaydi
        self.assertEqual(self.client.post(f"/admin/staff/role/{locked.pk}/delete/", {"post": "yes"}).status_code, 403)
