"""Admin API 9d: foydalanuvchilar (bloklash, eksport), xodimlar, rollar, to'lovlar, sozlamalar."""
import io
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.admissions.models import Application
from apps.admissions.services import applications as admission
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import (PASSWORD, CacheClearMixin, captcha, client_for, make_candidate, make_mentor,
                                      make_staff)
from apps.courses.models import Lesson, LessonType, Module
from apps.courses.tests.factories import make_course
from apps.integrations import billing
from apps.integrations.base import IntegrationUnavailable
from apps.learning.models import Enrollment, LiveSession, TaskSubmission
from apps.payments.models import Invoice
from apps.staff.models import AuditLog, Role

from .test_auth import API, admin_client


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.super = make_staff(phone="998935559999", email="bosh@edu.test")
        self.as_super = admin_client(self.super)
        self.candidate = make_candidate()


class UserTests(Base):
    def login(self, password):
        client = APIClient()
        return client.post("/api/v1/auth/login",
                           {"phone": self.candidate.phone, "password": password, **captcha(client)}, format="json")

    def test_royxat_niqob_filtr_eksport(self):
        make_staff(phone="998935550010", role="Moderator", email="mod@edu.test")
        body = self.as_super.get(f"{API}/users?kind=candidate").json()
        self.assertEqual(body["counts"], {"all": 3, "candidates": 1, "staff": 2, "blocked": 0})
        row = body["items"][0]
        self.assertEqual((row["pinfl"], row["superAdmin"], row["enrollments"]), ("3" + "•" * 11 + "17", False, 0))
        self.assertNotIn("30101900000017", str(body))
        self.assertEqual(self.as_super.get(f"{API}/users?q=30101900000017").json()["total"], 1)   # to'liq JShShIR
        detail = self.as_super.get(f"{API}/users/{self.candidate.pk}").json()
        self.assertEqual(detail["citizen"]["passport"], "AB •••••67")
        response = self.as_super.get(f"{API}/users/export?kind=staff")
        from openpyxl import load_workbook
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual((sheet.max_row, sheet["A1"].value), (3, "F.I.Sh."))
        self.assertEqual(admin_client(make_mentor()).get(f"{API}/users").status_code, 403)

    def test_bloklash(self):
        url = f"{API}/users/{self.candidate.pk}/block"
        tokens = client_for(self.candidate)
        self.assertEqual(self.as_super.post(url, {}, format="json").status_code, 400)          # sabab majburiy
        body = self.as_super.post(url, {"reason": "Qoidabuzarlik"}, format="json").json()
        self.assertEqual((body["active"], body["blockedReason"]), (False, "Qoidabuzarlik"))
        self.assertEqual(tokens.get("/api/v1/me").status_code, 401)                            # sessiya bekor
        res = self.login(PASSWORD)
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (403, "ACCOUNT_BLOCKED"))
        res = self.login("Notogri#1")
        self.assertEqual(res.json()["error"]["code"], "INVALID_CREDENTIALS")                  # sir ochilmaydi
        self.assertTrue(self.as_super.delete(url).json()["active"])
        self.assertTrue(AuditLog.objects.filter(action="user.block").exists())

    def test_super_admin_himoyasi(self):
        self.assertEqual(self.as_super.post(f"{API}/users/{self.super.pk}/block", {"reason": "x"}, format="json")
                         .json()["error"]["code"], "NOT_ALLOWED")                              # o'zini
        other = make_staff(phone="998935559998")
        self.assertEqual(self.as_super.post(f"{API}/users/{other.pk}/block", {"reason": "x"}, format="json")
                         .status_code, 200)
        res = admin_client(other).get(f"{API}/me")
        self.assertEqual(res.status_code, 401)
        res = APIClient().post(f"{API}/auth/login", {"login": other.phone, "password": PASSWORD}, format="json")
        self.assertEqual(res.json()["error"]["code"], "ACCOUNT_BLOCKED")
        role = Role.objects.create(name="Kadrlar")
        for action in ("view", "update"):
            role.permissions.create(resource="staff", action=action)
        hr = admin_client(make_staff(phone="998935550020", role=role))
        self.assertEqual(hr.delete(f"{API}/users/{other.pk}/block").status_code, 403)          # super adminni emas
        self.assertEqual(hr.patch(f"{API}/staff/{self.super.pk}", {"fullName": "X"}, format="json").status_code, 403)


class StaffTests(Base):
    def test_xodim_qoshish_va_rol(self):
        moderator = Role.objects.get(name="Moderator")
        res = self.as_super.post(f"{API}/staff", {"fullName": "Yangi Xodim", "phone": "998935551234",
                                                  "email": "Yangi@Edu.test", "roleId": str(moderator.pk),
                                                  "password": "Boshlang#2026"}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["email"], body["role"]["name"], body["kind"]), ("yangi@edu.test", "Moderator", "staff"))
        self.assertIn("discussions.update", body["permissions"])
        user = User.objects.get(phone="998935551234")
        self.assertTrue(user.check_password("Boshlang#2026"))
        good = {"email": "b@edu.test", "password": "Boshlang#2026"}
        cases = [({**good, "phone": self.candidate.phone}, "PHONE_TAKEN"),
                 ({**good, "phone": "998935551235", "email": "yangi@edu.test"}, "EMAIL_TAKEN"),
                 ({"phone": "998935551236", "email": "c@edu.test"}, "VALIDATION_ERROR"),       # parolsiz
                 ({"phone": "998935551238", "password": "Boshlang#2026"}, "VALIDATION_ERROR"),  # emailsiz
                 ({**good, "phone": "12345"}, "VALIDATION_ERROR"),
                 ({**good, "phone": "998935551237", "password": "123"}, "VALIDATION_ERROR")]   # zaif parol
        for data, code in cases:
            res = self.as_super.post(f"{API}/staff", {"fullName": "X", **data}, format="json")
            self.assertEqual(res.json()["error"]["code"], code, data)

        res = self.as_super.patch(f"{API}/staff/{user.pk}", {"roleId": None}, format="json")
        self.assertIsNone(res.json()["role"])
        self.assertEqual(self.as_super.post(f"{API}/staff/{user.pk}/password", {"password": "Yangi#Parol2026"},
                                            format="json").status_code, 204)
        res = APIClient().post(f"{API}/auth/login", {"login": "yangi@edu.test", "password": "Yangi#Parol2026"},
                               format="json")
        self.assertEqual(res.status_code, 200)

    def test_super_admin_rolini_faqat_super_beradi_va_oxirgisi_qoladi(self):
        locked = Role.objects.get(locked=True)
        role = Role.objects.create(name="Kadrlar")
        for action in ("view", "create", "update"):
            role.permissions.create(resource="staff", action=action)
        hr = admin_client(make_staff(phone="998935550020", role=role))
        res = hr.post(f"{API}/staff", {"fullName": "X", "phone": "998935551240", "email": "x@edu.test",
                                       "password": "Boshlang#2026",
                                       "roleId": str(locked.pk)}, format="json")
        self.assertEqual(res.status_code, 403)
        res = self.as_super.patch(f"{API}/staff/{self.super.pk}", {"roleId": None}, format="json")
        self.assertEqual(res.json()["error"]["code"], "NOT_ALLOWED")                          # oxirgi super admin


class RoleTests(Base):
    def test_rollar_crud(self):
        body = self.as_super.get(f"{API}/roles").json()
        self.assertEqual(len(body["resources"]), 11)
        locked = next(r for r in body["items"] if r["locked"])
        self.assertEqual(len(locked["permissions"]), 44)
        res = self.as_super.post(f"{API}/roles", {"name": "Hududiy koordinator",
                                                  "permissions": ["applications.view", "groups.view"]},
                                 format="json")
        self.assertEqual((res.status_code, res.json()["permissions"]), (201, ["applications.view", "groups.view"]))
        role_id = res.json()["id"]
        res = self.as_super.patch(f"{API}/roles/{role_id}", {"permissions": ["groups.fly"]}, format="json")
        self.assertEqual(res.status_code, 400)
        res = self.as_super.patch(f"{API}/roles/{role_id}", {"name": "moderator"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "NAME_TAKEN")
        self.assertEqual(self.as_super.patch(f"{API}/roles/{locked['id']}", {"name": "X"}, format="json")
                         .json()["error"]["code"], "NOT_ALLOWED")
        user = make_staff(phone="998935550030", role=Role.objects.get(pk=role_id))
        self.assertEqual(admin_client(user).get(f"{API}/applications").status_code, 200)
        self.assertEqual(self.as_super.delete(f"{API}/roles/{role_id}").json()["error"]["code"], "ROLE_IN_USE")
        user.role = None
        user.save()
        self.assertEqual(self.as_super.delete(f"{API}/roles/{role_id}").status_code, 204)


class PaymentTests(Base):
    def setUp(self):
        super().setUp()
        self.course = make_course()
        self.group = make_group(self.course, capacity=1)
        self.app = Application.objects.create(candidate=self.candidate, group=self.group)
        admission.approve(self.app, self.super)
        self.invoice = Invoice.objects.get()
        self.finance = admin_client(make_staff(phone="998935550040", role="Moliyachi"))

    def test_royxat_hisobot_eksport(self):
        month = f"{timezone.localdate():%Y-%m}"
        body = self.finance.get(f"{API}/payments?month={month}").json()
        self.assertEqual((body["total"], body["counts"]["pending"], body["pageTotal"]), (1, 1, 1_500_000))
        self.assertEqual(self.finance.get(f"{API}/payments?month=2020-01").json()["total"], 0)
        self.assertEqual(self.finance.get(f"{API}/payments?q={self.candidate.phone}").json()["total"], 1)
        summary = self.finance.get(f"{API}/payments/summary").json()
        self.assertEqual((summary["month"], summary["pending"]["count"], summary["paid"]["total"]), (month, 1, 0))
        response = self.finance.get(f"{API}/payments/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(admin_client(make_mentor()).get(f"{API}/payments").status_code, 403)

    def test_tekshirish_qolda_va_muammo(self):
        url = f"{API}/payments/{self.invoice.pk}"
        self.assertEqual(self.finance.post(f"{url}/check").json()["status"], "pending")         # mock — to'lanmagan
        with mock.patch.object(billing, "is_paid", side_effect=IntegrationUnavailable("x")):
            self.assertEqual(self.finance.post(f"{url}/check").status_code, 503)
        with mock.patch.object(billing, "is_paid", return_value=True):
            body = self.finance.post(f"{url}/check").json()
        self.assertEqual((body["status"], body["paidSource"]), ("paid", "admin_check"))
        self.assertTrue(Enrollment.objects.filter(user=self.candidate, group=self.group).exists())
        self.assertEqual(self.finance.post(f"{url}/mark-paid", {"comment": "x"}, format="json")
                         .json()["error"]["code"], "ALREADY_PAID")

        # joy qolmagan guruhga ikkinchi talaba qo'lda to'lasa — "e'tibor kerak"
        other = make_candidate("998901112299", "30101900000099")
        app = Application.objects.create(candidate=other, group=self.group)
        Application.objects.filter(pk=app.pk).update(status="approved")
        late = Invoice.objects.create(application=app, user=other, amount=1_500_000,
                                      expires_at=timezone.now() + timedelta(days=3))
        url = f"{API}/payments/{late.pk}"
        self.assertEqual(self.finance.post(f"{url}/mark-paid", {}, format="json").status_code, 400)  # izoh
        body = self.finance.post(f"{url}/mark-paid", {"comment": "Kvitansiya №12"}, format="json").json()
        self.assertEqual((body["status"], body["needsAttention"]), ("paid", True))
        self.assertEqual(self.finance.get(f"{API}/payments?needsAttention=true").json()["total"], 1)
        body = self.finance.post(f"{url}/resolve", {"comment": "Pul qaytarildi"}, format="json").json()
        self.assertFalse(body["needsAttention"])
        self.assertEqual(self.finance.post(f"{url}/resolve", {"comment": "yana"}, format="json").status_code, 422)
        self.assertTrue(AuditLog.objects.filter(action="payment.resolve").exists())

    def test_raqamsiz_invoice_billingda_ochiladi(self):
        Invoice.objects.filter(pk=self.invoice.pk).update(number=None)
        body = self.finance.post(f"{API}/payments/{self.invoice.pk}/check").json()
        self.assertTrue(body["number"])


class SettingsTests(Base):
    def test_sozlamalar_va_standart_qiymatlar(self):
        body = self.as_super.get(f"{API}/settings").json()
        self.assertEqual((body["learning"]["examAttempts"], body["integrationMode"]), (3, "mock"))
        self.assertEqual({row["key"] for row in body["integrations"]}, {"iiv", "sms", "billing", "email", "zoom"})
        self.assertNotIn("password", str(body).lower())
        res = self.as_super.patch(f"{API}/settings", {"examAttempts": 5, "examPassScore": 80, "quizPassScore": 60,
                                                      "videoMinWatchPct": 90, "taskLateHours": 24}, format="json")
        self.assertEqual(res.json()["learning"]["examAttempts"], 5)
        self.assertEqual(self.as_super.patch(f"{API}/settings", {"examPassScore": 0}, format="json").status_code,
                         400)
        self.assertEqual(admin_client(make_staff(phone="998935550040", role="Moliyachi"))
                         .get(f"{API}/settings").status_code, 403)

        course = make_course()
        module = Module.objects.create(course=course, title="Yangi", order=5)
        exam = self.as_super.put(f"{API}/modules/{module.pk}/exam", {}, format="json").json()
        self.assertEqual((exam["attempts"], exam["passScore"]), (5, 80))
        old = course.modules.get(order=1).exam
        self.assertEqual(old.attempts, 3)                                                   # mavjudi o'zgarmaydi
        video = Lesson.objects.create(module=module, type=LessonType.ZOOM_VIDEO, title="V")
        material = self.as_super.put(f"{API}/lessons/{video.pk}/material",
                                     {"source": "url", "url": "https://v.example.uz/1.mp4", "durationSec": 60},
                                     format="json").json()["material"]
        self.assertEqual(material["minWatchPct"], 90)
        quiz = Lesson.objects.create(module=module, type=LessonType.QUIZ, title="Q")
        material = self.as_super.put(f"{API}/lessons/{quiz.pk}/quiz", {"questions": [
            {"kind": "short", "text": "?", "answerText": "!"}]}, format="json").json()["material"]
        self.assertEqual(material["passScore"], 60)

        group = make_group(course, starts_on=timezone.localdate() - timedelta(days=1))
        enrollment = Enrollment.objects.create(user=self.candidate, course=course, group=group)
        task = course.modules.get(order=1).lessons.get(type=LessonType.TASK)
        TaskSubmission.objects.create(enrollment=enrollment, lesson=task,
                                      submitted_at=timezone.now() - timedelta(hours=30))
        self.assertEqual(self.as_super.get(f"{API}/dashboard").json()["tasks"]["late"], 1)   # 24 soat

    def test_jonli_dars_havolasi_vaqtida_ochiladi(self):
        from apps.siteconfig.services import config

        course = make_course()
        live = Lesson.objects.create(module=course.modules.get(order=1), type=LessonType.ZOOM, title="Jonli",
                                     order=0)
        group = make_group(course, starts_on=timezone.localdate() - timedelta(days=1))
        Enrollment.objects.create(user=self.candidate, course=course, group=group)
        session = LiveSession.objects.get(group=group, lesson=live)
        session.join_url, session.starts_at = "https://zoom.us/j/1", timezone.now() + timedelta(hours=2)
        session.save()
        client = client_for(self.candidate)
        url = f"/api/v1/courses/{course.pk}/lessons/{live.pk}/material"
        self.assertEqual(client.get(url).json()["content"]["joinUrl"], "https://zoom.us/j/1")   # standart — doim
        config.save({"live_link_before_min": 30})
        self.assertIsNone(client.get(url).json()["content"]["joinUrl"])
        session.starts_at = timezone.now() + timedelta(minutes=20)
        session.save()
        self.assertEqual(client.get(url).json()["content"]["joinUrl"], "https://zoom.us/j/1")

    def test_django_admin_sahifasi(self):
        self.client.force_login(User.objects.create_superuser(phone="998930000088", password=PASSWORD))
        self.assertEqual(self.client.get("/admin/siteconfig/siteconfig/").status_code, 200)

