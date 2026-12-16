"""10a: sertifikat — qaror, tavsiya, raqamlash, PDF, talaba sahifasi, ochiq tekshirish, bekor qilish."""
from datetime import date

from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.admissions.tests.factories import make_group
from apps.backoffice.tests.test_auth import API, admin_client
from apps.common.tests.helpers import CacheClearMixin, client_for, make_candidate, make_mentor, make_staff
from apps.courses.models import Course, CourseAccess, Lesson, LessonText, LessonType, Mentor, Module
from apps.discussions.services import chat as chat_service
from apps.learning.models import Enrollment, LessonProgress
from apps.siteconfig.services import config as siteconfig
from apps.staff.models import AuditLog, Role

from ..models import Certificate
from ..services import issuing, pdf


def small_course():
    mentor = Mentor.objects.create(name="Sinov Mentorov", position="O'qituvchi", bio="To'qima.")
    course = Course.objects.create(title="Baholash asoslari", category="Gapirish", access=CourseAccess.GROUP,
                                   price=1_000_000, hours=48, summary="Qisqa.", is_published=True, mentor=mentor)
    module = Module.objects.create(course=course, title="Yagona bo'lim", order=1)
    lesson = Lesson.objects.create(module=module, type=LessonType.TEXT, title="Matn", order=1)
    LessonText.objects.create(lesson=lesson, body_html="<p>Matn</p>", read_min=5)
    return course, lesson


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(phone="998935559999")
        self.as_admin = admin_client(self.admin)
        self.course, self.lesson = small_course()
        self.group = make_group(self.course, starts_on=date(2026, 11, 2), ends_on=date(2026, 12, 4))
        self.good = make_candidate("998901220001", "30101900022001")
        self.weak = make_candidate("998901220002", "30101900022002")
        self.e_good = Enrollment.objects.create(user=self.good, course=self.course, group=self.group)
        self.e_weak = Enrollment.objects.create(user=self.weak, course=self.course, group=self.group)
        LessonProgress.objects.create(enrollment=self.e_good, lesson=self.lesson, opened_at=timezone.now(),
                                      read_at=timezone.now())
        self.url = f"{API}/groups/{self.group.pk}/certificates"

    def decide(self, action, ids=None, client=None, **extra):
        data = {"action": action, **extra}
        if ids is not None:
            data["enrollmentIds"] = [str(i) for i in ids]
        return (client or self.as_admin).post(self.url, data, format="json")


class DecisionTests(Base):
    def test_tavsiya_va_berish(self):
        body = self.as_admin.get(self.url).json()
        self.assertEqual(body["counts"], {"total": 2, "recommended": 1, "issued": 0, "denied": 0, "undecided": 2})
        weak = next(r for r in body["items"] if r["enrollmentId"] == str(self.e_weak.pk))
        self.assertEqual((weak["recommended"], weak["reasons"]), (False, ["1 ta dars bajarilmagan"]))

        res = self.decide("issue", recommended=True, issuedOn="2026-12-10")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["done"], res.json()["counts"]["issued"]), (1, 1))
        certificate = Certificate.objects.get()
        self.assertEqual((certificate.display_number, certificate.register_number, certificate.register_year),
                         ("MO 100001", 100001, 2026))
        self.assertEqual((certificate.full_name, certificate.course_title, certificate.hours,
                          str(certificate.issued_on)), ("SINOVOV SINOV", "Baholash asoslari", 48, "2026-12-10"))
        self.assertTrue(certificate.pdf.read().startswith(b"%PDF"))
        self.e_good.refresh_from_db()
        self.assertEqual(self.e_good.certificate_decision, "issued")
        self.assertTrue(AuditLog.objects.filter(action="certificate.issue").exists())

        # ikkinchi marta — o'tkazib yuboriladi
        res = self.decide("issue", [self.e_good.pk]).json()
        self.assertEqual((res["done"], res["skipped"][0]["reason"]), (0, "sertifikat allaqachon berilgan"))
        res = self.decide("deny", [self.e_good.pk]).json()
        self.assertEqual(res["skipped"][0]["reason"], "sertifikat berilgan — avval uni bekor qiling")

    def test_rad_etish_chat_yopiladi(self):
        chat = chat_service.chat_of(self.group)
        self.decide("deny", [self.e_weak.pk], note="Darslar tugatilmagan")
        chat.refresh_from_db()
        self.assertFalse(chat.is_closed)                        # hali bittasiga qaror yo'q
        res = self.decide("issue", [self.e_good.pk]).json()
        self.assertTrue(res["chatClosed"])
        chat.refresh_from_db()
        self.assertTrue(chat.is_closed)

        body = client_for(self.weak).get(f"/api/v1/courses/{self.course.pk}/enrollment").json()
        self.assertEqual(body["certificate"], {"decision": "denied", "id": None, "number": None, "issuedOn": None})
        body = client_for(self.good).get(f"/api/v1/courses/{self.course.pk}/enrollment").json()
        self.assertEqual((body["certificate"]["decision"], body["certificate"]["number"]), ("issued", "MO 100001"))

        self.assertEqual(self.decide("clear", [self.e_weak.pk]).json()["done"], 1)
        self.e_weak.refresh_from_db()
        self.assertEqual(self.e_weak.certificate_decision, "")

    def test_kirish_tekshiruvi(self):
        other = make_group(self.course, title="Boshqa")
        stranger = Enrollment.objects.create(user=make_candidate("998901220003", "30101900022003"),
                                             course=self.course, group=other)
        res = self.decide("issue", [stranger.pk])
        self.assertEqual(res.json()["error"]["code"], "NOT_IN_GROUP")
        self.assertEqual(self.decide("issue").status_code, 400)                      # hech kim tanlanmagan
        mentor = make_mentor(groups=[self.group])
        as_mentor = admin_client(mentor)
        self.assertEqual(as_mentor.get(self.url).status_code, 200)                   # mentor ko'radi
        self.assertEqual(self.decide("issue", [self.e_good.pk], client=as_mentor).status_code, 403)
        self.assertEqual(admin_client(make_mentor("998935550005")).get(self.url).status_code, 403)


class NumberingTests(Base):
    def issue(self, enrollment, issued_on):
        return self.decide("issue", [enrollment.pk], issuedOn=issued_on)

    def test_oraliq_va_yil(self):
        siteconfig.save({"certificate_number_start": 3408, "certificate_register_start": 1108})
        LessonProgress.objects.create(enrollment=self.e_weak, lesson=self.lesson, read_at=timezone.now())
        self.issue(self.e_good, "2026-12-30")
        self.issue(self.e_weak, "2027-01-03")
        first, second = Certificate.objects.order_by("number")
        self.assertEqual((first.number, first.register_number), (3409, 1109))
        self.assertEqual((second.number, second.register_number, second.register_year), (3410, 1109, 2027))

        # bekor qilingan raqam qayta ishlatilmaydi; qayta berilganda yangi raqam
        self.as_admin.post(f"{API}/certificates/{second.pk}/revoke", {"reason": "Xato sana"}, format="json")
        self.issue(self.e_weak, "2027-01-05")
        third = Certificate.objects.order_by("-number").first()
        self.assertEqual((third.number, third.register_number), (3411, 1110))

        # oraliq boshi pastga tushirilsa ham takrorlanmaydi
        siteconfig.save({"certificate_number_start": 1, "certificate_register_start": 1})
        enrollment = Enrollment.objects.create(user=make_candidate("998901220004", "30101900022004"),
                                               course=self.course, group=self.group)
        LessonProgress.objects.create(enrollment=enrollment, lesson=self.lesson, read_at=timezone.now())
        self.issue(enrollment, "2027-02-01")
        self.assertEqual(Certificate.objects.order_by("-number").first().number, 3412)


class StudentAndVerifyTests(Base):
    def setUp(self):
        super().setUp()
        self.decide("issue", [self.e_good.pk])
        self.certificate = Certificate.objects.get()

    def test_talaba_sahifasi(self):
        items = client_for(self.good).get("/api/v1/certificates").json()["items"]
        self.assertEqual((len(items), items[0]["number"], items[0]["valid"]), (1, "MO 100001", True))
        res = client_for(self.good).get(f"/api/v1/certificates/{self.certificate.pk}/pdf")
        self.assertEqual((res.status_code, res["Content-Type"]), (200, "application/pdf"))
        self.assertEqual(client_for(self.weak).get(f"/api/v1/certificates/{self.certificate.pk}/pdf").status_code,
                         404)
        self.assertEqual(client_for(self.weak).get("/api/v1/certificates/yoq/pdf").status_code, 404)

    def test_ochiq_tekshirish_va_bekor_qilish(self):
        public = APIClient()
        url = f"/api/v1/certificates/verify/{self.certificate.code}"
        body = public.get(url).json()
        self.assertEqual((body["valid"], body["fullName"], body["number"], body["revokedAt"]),
                         (True, "SINOVOV SINOV", "MO 100001", None))
        self.assertNotIn("id", body)
        self.assertEqual(public.get(url + "/pdf").status_code, 200)
        self.assertEqual(public.get("/api/v1/certificates/verify/" + "0" * 32).status_code, 404)
        self.assertEqual(public.get("/api/v1/certificates/verify/qisqa").status_code, 404)

        moderator = Role.objects.create(name="Kuzatuvchi")
        for action in ("view", "update"):
            moderator.permissions.create(resource="candidates", action=action)
        revoke = f"{API}/certificates/{self.certificate.pk}/revoke"
        res = admin_client(make_staff(phone="998935550006", role=moderator)).post(revoke, {"reason": "x"},
                                                                                     format="json")
        self.assertEqual(res.status_code, 403)                                        # `candidates.delete` kerak
        body = self.as_admin.post(revoke, {"reason": "Ma'lumot xato"}, format="json").json()
        self.assertEqual((body["valid"], body["revokedReason"]), (False, "Ma'lumot xato"))
        self.assertEqual(self.as_admin.post(revoke, {"reason": "yana"}, format="json").status_code, 422)
        self.assertFalse(public.get(url).json()["valid"])
        self.assertEqual(public.get(url + "/pdf").json()["error"]["code"], "CERTIFICATE_REVOKED")
        self.e_good.refresh_from_db()
        self.assertEqual(self.e_good.certificate_decision, "")

    def test_reestr(self):
        body = self.as_admin.get(f"{API}/certificates?q=100001").json()
        self.assertEqual(body["total"], 1)
        for query, total in (("q=SINOVOV", 1), ("q=30101900022001", 1), ("year=2025", 0), ("valid=false", 0),
                             (f"groupId={self.group.pk}", 1), (f"courseId={self.course.pk}", 1)):
            self.assertEqual(self.as_admin.get(f"{API}/certificates?{query}").json()["total"], total, query)
        detail = self.as_admin.get(f"{API}/certificates/{self.certificate.pk}").json()
        self.assertEqual(detail["registerNumber"], 100001)
        res = self.as_admin.get(f"{API}/certificates/{self.certificate.pk}/pdf")
        self.assertEqual(res["Content-Type"], "application/pdf")
        mentor = admin_client(make_mentor("998935550007", groups=[make_group(self.course, title="Boshqa")]))
        self.assertEqual(mentor.get(f"{API}/certificates/{self.certificate.pk}").status_code, 404)   # o'z guruhi emas

    def test_pdf_yoq_bolsa_qayta_yaratiladi_va_admin(self):
        self.certificate.pdf.delete(save=True)
        res = client_for(self.good).get(f"/api/v1/certificates/{self.certificate.pk}/pdf")
        self.assertEqual(b"".join(res.streaming_content)[:4], b"%PDF")
        self.client.force_login(User.objects.create_superuser(phone="998930000077", password="x"))
        self.assertEqual(self.client.get("/admin/certificates/certificate/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/certificates/certificate/{self.certificate.pk}/change/")
                         .status_code, 200)
        self.assertEqual(self.client.get(f"/admin/certificates/certificate/{self.certificate.pk}/pdf/")
                         .status_code, 200)
        res = self.client.post("/admin/certificates/certificate/",
                               {"action": "regenerate", "_selected_action": [str(self.certificate.pk)]})
        self.assertEqual(res.status_code, 302)


class ServiceTests(Base):
    def test_raqam_band_bolsa_qayta_urinadi(self):
        taken = Certificate.objects.create(
            enrollment=self.e_weak, user=self.weak, course=self.course, group=self.group, number=100001,
            register_year=2026, register_number=100001, code="b" * 32, last_name="A", first_name="B",
            course_title="K", starts_on=self.group.starts_on, ends_on=self.group.ends_on, issued_on=date(2026, 1, 1))
        real = issuing._numbers
        calls = []

        def stale(year):                                  # birinchi urinishda boshqa so'rov olgan raqam
            calls.append(year)
            return (100001, 100001) if len(calls) == 1 else real(year)

        with mock.patch.object(issuing, "_numbers", side_effect=stale):
            certificate, problem = issuing.issue(self.e_good, self.admin, date(2026, 6, 1))
        self.assertEqual((problem, certificate.number, len(calls)), (None, 100002, 2))
        with mock.patch.object(issuing, "_numbers", return_value=(taken.number, 1)), self.assertRaises(Exception):
            issuing._create(Enrollment.objects.create(user=make_candidate("998901220009", "30101900022009"),
                                                      course=self.course, group=make_group(self.course)),
                            self.admin, date(2026, 6, 1))

    def test_iiv_malumotisiz_va_tekin_kurs(self):
        user = User.objects.create_user(phone="998901220010", password="x", full_name="Aliyev Vali Karimovich")
        enrollment = Enrollment.objects.create(user=user, course=self.course, group=self.group)
        LessonProgress.objects.create(enrollment=enrollment, lesson=self.lesson, read_at=timezone.now())
        certificate, _ = issuing.issue(enrollment, self.admin)
        self.assertEqual((certificate.last_name, certificate.first_name, certificate.middle_name, certificate.pinfl),
                         ("Aliyev", "Vali", "Karimovich", ""))
        self.assertEqual(issuing.clear(enrollment, self.admin), issuing.ISSUED_FIRST)
        free = Enrollment.objects.create(user=user, course=small_course()[0])
        self.assertEqual(issuing.issue(free, self.admin), (None, issuing.NO_GROUP))
        self.assertEqual(issuing.deny(free, self.admin), issuing.NO_GROUP)
        empty = Course.objects.create(title="Bo'sh", category="X", hours=1, mentor=self.course.mentor)
        snap = type("Snap", (), {"rows": [], "exams": [], "final": None})()
        self.assertEqual(issuing.recommendation(snap), (False, ["kursda dars yo'q"]))
        self.assertFalse(issuing.close_chat_if_done(make_group(empty), self.admin))   # chat yo'q


class PdfTests(TestCase):
    def test_sana_matni(self):
        self.assertEqual(pdf.date_range(date(2026, 12, 1), date(2026, 12, 15)), "2026-yil 1-15 - dekabr kunlari")
        self.assertEqual(pdf.date_range(date(2026, 11, 20), date(2027, 1, 15)),
                         "2027-yil 20-noyabr - 15-yanvar kunlari")

    @override_settings(CERTIFICATE_VERIFY_URL="https://verify.example.uz/c/{code}", BACKEND_URL="")
    def test_qr_manzili(self):
        self.assertEqual(pdf.verify_url("abc"), "https://verify.example.uz/c/abc")
        with override_settings(CERTIFICATE_VERIFY_URL="", BACKEND_URL="https://api.example.uz/"):
            self.assertEqual(pdf.verify_url("abc"), "https://api.example.uz/api/v1/certificates/verify/abc/pdf")
        with override_settings(CERTIFICATE_VERIFY_URL=""):
            self.assertEqual(pdf.verify_url("abc"), "abc")


class SettingsTests(Base):
    def test_sozlamalar(self):
        body = self.as_admin.get(f"{API}/settings").json()
        self.assertEqual((body["certificate"]["certificateNumberStart"], body["certificate"]["certificateSignerName"]),
                         (100000, "Lutfiyev N.G'"))
        self.assertNotIn("certificateNumberStart", body["learning"])
        body = self.as_admin.patch(f"{API}/settings", {"certificateSignerName": "To'qimov T.T."},
                                   format="json").json()
        self.assertEqual(body["certificate"]["certificateSignerName"], "To'qimov T.T.")
