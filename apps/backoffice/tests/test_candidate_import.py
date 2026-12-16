"""9e: talabalarni Excel'dan guruhga biriktirish (to'lovsiz, darhol o'qiydi)."""
import io
from datetime import datetime
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import CitizenProfile, User
from apps.admissions.models import Application, ApplicationStatus
from apps.admissions.services import applications as admission
from apps.admissions.services import importer
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import CacheClearMixin, captcha, make_candidate, make_staff
from apps.courses.tests.factories import make_course
from apps.integrations import sms
from apps.learning.models import Enrollment
from apps.payments.models import Invoice, InvoiceStatus
from apps.staff.models import AuditLog

from .test_auth import API, admin_client


def workbook(rows, headers=importer.HEADERS):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    buffer.name = "talabalar.xlsx"
    buffer.seek(0)
    return buffer


def person(phone, pinfl, passport="AC7654321", last="To'qimova", first="Lola", email=""):
    return [phone, pinfl, passport, last, first, "Anvarovna", datetime(1991, 5, 4), "ayol", "Samarqand",
            "Samarqand shahar IIB", "12.03.2031", email]


class CandidateImportTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(phone="998935559999")
        self.client = admin_client(self.admin)
        self.course = make_course()
        self.group = make_group(self.course)
        self.url = f"{API}/groups/{self.group.pk}/candidates/import"

    def upload(self, rows, dry=False, **kwargs):
        url = self.url + ("?dryRun=true" if dry else "")
        return self.client.post(url, {"file": workbook(rows, **kwargs)}, format="multipart")

    def test_shablon(self):
        from openpyxl import load_workbook

        response = self.client.get(f"{API}/groups/{self.group.pk}/candidates/template")
        book = load_workbook(io.BytesIO(response.content))
        self.assertEqual([c.value for c in book.active[1]], importer.HEADERS)
        self.assertEqual(book.active.title, "Talabalar")
        rows, errors = importer.parse(response.content)              # bo'sh shablon — namuna yuklanmaydi
        self.assertEqual((rows, errors[0]["message"]), ([], "Faylda talaba yo'q."))
        sample = [c.value for c in book["Namuna"][2]]                # namuna qatori o'zi to'g'ri
        self.assertEqual(self.upload([sample], dry=True).json()["new"], 1)

    def test_tekshirish_va_saqlash(self):
        existing = make_candidate("998901110001", "30101900000101")
        application = Application.objects.create(candidate=existing, group=self.group)
        admission.approve(application, self.admin)                   # invoice ochilgan, to'lanmagan
        rows = [person(998901110002, "30101900000102", email="lola@example.uz"),   # Excel raqam qilib saqlagan
                person("90 111 00 03", "30101900000103"),
                person("998901110001", "30101900000101", last="Boshqa")]
        body = self.upload(rows, dry=True).json()
        self.assertEqual(body, {"new": 2, "existing": 1, "already": 0, "saved": False})
        self.assertFalse(User.objects.filter(phone="998901110002").exists())

        sent = []
        with mock.patch.object(sms, "send", side_effect=lambda phone, text: sent.append((phone, text))):
            response = self.upload(rows)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["notified"], {"sms": 2, "email": 1, "failed": 0})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Enrollment.objects.filter(group=self.group).count(), 3)
        citizen = CitizenProfile.objects.get(pinfl="30101900000102")
        self.assertEqual((citizen.user.phone, citizen.user.full_name, citizen.sex, citizen.passport_number,
                          str(citizen.birth_date), str(citizen.passport_expires)),
                         ("998901110002", "To'qimova Lola Anvarovna", "2", "7654321", "1991-05-04", "2031-03-12"))
        self.assertEqual(User.objects.get(phone="998901110003").email, "")
        existing.refresh_from_db()
        self.assertEqual(existing.citizen.last_name, "SINOVOV")                 # bor talaba o'zgarmaydi
        application.refresh_from_db()
        self.assertTrue(application.paid_at)
        self.assertEqual(Invoice.objects.get(application=application).status, InvoiceStatus.CANCELLED)
        new_app = Application.objects.get(candidate__phone="998901110002")
        self.assertEqual((new_app.status, bool(new_app.paid_at), new_app.invoices.count()),
                         (ApplicationStatus.APPROVED, True, 0))
        self.assertTrue(AuditLog.objects.filter(action="group.import_candidates").exists())

        # SMS'dagi parol bilan talaba saytga kiradi
        phone, text = next(item for item in sent if item[0] == "998901110002")
        password = text.split("parol: ")[1].split(".")[0]
        client = APIClient()
        res = client.post("/api/v1/auth/login", {"phone": phone, "password": password, **captcha(client)},
                          format="json")
        self.assertEqual(res.status_code, 200)

        # qayta yuklansa — hech kim ikki marta qo'shilmaydi
        body = self.upload(rows).json()
        self.assertEqual((body["new"], body["existing"], body["already"]), (0, 0, 3))
        self.assertEqual(Enrollment.objects.filter(group=self.group).count(), 3)

    def test_xato_qatorlar_hech_narsa_saqlanmaydi(self):
        make_staff(phone="998935550001")
        make_candidate("998901110010", "30101900000110")
        other = make_candidate("998901110011", "30101900000111")
        second = make_group(self.course, title="Boshqa")
        Enrollment.objects.create(user=other, course=self.course, group=second)
        applied = make_candidate("998901110012", "30101900000112")
        Application.objects.create(candidate=applied, group=second)
        rows = [person("998901110020", "30101900000120"),                       # to'g'ri
                person("12345", "30101900000121"),
                person("998901110022", "301019"),
                person("998901110023", "30101900000123", passport="A1234567"),
                person("998901110020", "30101900000124"),                       # telefon takror
                person("998935550001", "30101900000125"),                       # xodim
                person("998901110010", "30101900000126"),                       # telefon boshqa JShShIR bilan
                person("998901110027", "30101900000110"),                       # JShShIR boshqa telefon bilan
                person("998901110011", "30101900000111"),                       # boshqa guruhda o'qiyapti
                person("998901110012", "30101900000112"),                       # boshqa guruhga arizasi bor
                ["998901110029", "30101900000129", "AB1234567", "", "Ism"]]
        response = self.upload(rows)
        self.assertEqual(response.status_code, 400)
        details = response.json()["error"]["details"]
        self.assertEqual([r["row"] for r in details["rows"]], list(range(3, 13)))
        self.assertIn("Familiya", details["rows"][-1]["message"])
        self.assertEqual(details["new"], 1)
        self.assertFalse(User.objects.filter(phone="998901110020").exists())

        bad_sex = person("998901110030", "30101900000130")
        bad_sex[7] = "x"
        bad_date = person("998901110031", "30101900000131")
        bad_date[6] = "1991/31/31"
        bad_email = person("998901110032", "30101900000132", email="yoq")
        details = self.upload([bad_sex, bad_date, bad_email]).json()["error"]["details"]
        self.assertEqual(len(details["rows"]), 3)
        self.assertEqual(self.upload([]).json()["error"]["details"]["rows"][0]["row"], None)   # bo'sh fayl
        res = self.client.post(self.url, {"file": io.BytesIO(b"emas")}, format="multipart")
        self.assertEqual(res.json()["error"]["details"]["fields"]["file"], ["Excel fayl o'qilmadi (.xlsx kerak)."])

    @mock.patch.object(importer, "MAX_ROWS", 2)
    def test_qator_chegarasi(self):
        rows = [person(f"99890111004{i}", f"3010190000014{i}") for i in range(3)]
        self.assertEqual(self.upload(rows).status_code, 400)

    @override_settings(CANDIDATE_IMPORT_SMS=False, CANDIDATE_IMPORT_EMAIL=False)
    def test_orindan_kop_saqlanadi_xabar_ochirilgan(self):
        self.group.capacity = 1
        self.group.save()
        waiting = make_candidate("998901110050", "30101900000150")
        pending = Application.objects.create(candidate=waiting, group=self.group)
        rows = [person("998901110051", "30101900000151", email="a@example.uz"),
                person("998901110052", "30101900000152")]
        with mock.patch.object(sms, "send") as send:
            body = self.upload(rows).json()
        send.assert_not_called()
        self.assertEqual((body["new"], body["notified"]), (2, {"sms": 0, "email": 0, "failed": 0}))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.group.paid_count, 2)                              # o'rin 1, saqlandi
        pending.refresh_from_db()
        self.assertEqual(pending.status, ApplicationStatus.REJECTED)            # joy to'ldi — qabul yopildi

    def test_xabar_xatosi_importni_buzmaydi(self):
        from apps.integrations.base import IntegrationUnavailable

        rows = [person("998901110060", "30101900000160", email="b@example.uz")]
        with mock.patch.object(sms, "send", side_effect=IntegrationUnavailable("x")), \
                mock.patch.object(importer, "send_mail", side_effect=RuntimeError("x")):
            body = self.upload(rows).json()
        self.assertEqual((body["saved"], body["notified"]), (True, {"sms": 0, "email": 0, "failed": 2}))
        self.assertTrue(Enrollment.objects.filter(user__phone="998901110060").exists())

    def test_ruxsat(self):
        mentor = make_staff(phone="998935550002", role=None)
        self.group.mentors.add(mentor)
        res = admin_client(mentor).post(self.url, {"file": workbook([])}, format="multipart")
        self.assertEqual(res.status_code, 403)                                  # mentorlik — faqat ko'rish
        res = admin_client(make_staff(phone="998935550003", role="Moliyachi")).get(
            f"{API}/groups/{self.group.pk}/candidates/template")
        self.assertEqual(res.status_code, 403)
