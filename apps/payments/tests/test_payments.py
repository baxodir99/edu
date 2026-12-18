import io
from datetime import timedelta
from unittest import mock

import requests
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.admissions.models import Application, ApplicationStatus
from apps.admissions.services import applications as admission
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import PASSWORD, client_for, make_candidate
from apps.courses.tests.factories import make_course
from apps.integrations import billing
from apps.integrations.base import IntegrationError, IntegrationUnavailable
from apps.learning.models import Enrollment

from ..models import Invoice, InvoiceStatus
from ..services import invoices

_seq = iter(range(10, 99))


def candidate():
    n = next(_seq)
    return make_candidate(phone=f"9989011100{n}", pinfl=f"301019000000{n}")


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(phone="998930000001", password=PASSWORD)
        self.course = make_course()
        self.group = make_group(self.course, capacity=2)

    def approved(self, group=None, user=None):
        user = user or candidate()
        application = Application.objects.create(candidate=user, group=group or self.group)
        admission.approve(application, self.admin)
        return application, application.invoices.get()


class InvoiceLifecycleTests(Base):
    def test_tasdiqlanganda_invoice_ochiladi(self):
        application, invoice = self.approved()
        self.assertEqual((invoice.status, invoice.amount, len(invoice.number)), ("pending", 1_500_000, 12))
        self.assertAlmostEqual((invoice.expires_at - timezone.now()).days, 29, delta=1)
        self.assertEqual(invoice.user, application.candidate)

    def test_billing_ishlamasa_keyin_qayta_ochiladi(self):
        with mock.patch.object(billing, "create_invoice", side_effect=IntegrationUnavailable("x")):
            _, invoice = self.approved()
        self.assertIsNone(invoice.number)
        self.assertTrue(invoice.last_error)
        self.assertEqual(invoices.retry_unopened(), 1)
        invoice.refresh_from_db()
        self.assertTrue(invoice.number)
        self.assertEqual(invoice.last_error, "")

    @override_settings(BILLING_NOTE_TEXT="Edu kurs to'lovi")
    def test_izoh_env_dan(self):
        with mock.patch.object(billing, "create_invoice", wraps=billing.create_invoice) as create:
            self.approved()
        self.assertEqual(create.call_args.kwargs["note"],
                         f"Edu kurs to'lovi: {self.group.course.title} ({self.group.title})")

    def test_tekin_guruh_darhol_tolangan(self):
        _, invoice = self.approved(make_group(make_course(title="Bepul", price=0), title="Bepul"))
        self.assertEqual(invoice.status, "paid")
        self.assertEqual(Enrollment.objects.count(), 1)

    def test_tolash_oqishga_yozadi(self):
        application, invoice = self.approved()
        self.assertTrue(invoices.mark_paid(invoice, "test"))
        self.assertFalse(invoices.mark_paid(invoice, "test"))       # ikkinchi marta — o'zgarmaydi
        application.refresh_from_db()
        self.assertIsNotNone(application.paid_at)
        enrollment = Enrollment.objects.get()
        self.assertEqual((enrollment.group, enrollment.course, enrollment.status), (self.group, self.course, "active"))

    def test_joy_tolsa_qolganlar_rad_etiladi(self):
        _, first = self.approved()
        second_app, second = self.approved()
        waiting = Application.objects.create(candidate=candidate(), group=self.group)
        self.group.capacity = 1
        self.group.save()
        invoices.mark_paid(first, "test")
        second.refresh_from_db(), second_app.refresh_from_db(), waiting.refresh_from_db()
        self.assertEqual((second.status, second_app.status, waiting.status), ("cancelled", "rejected", "rejected"))
        self.assertEqual(second_app.reject_reason, invoices.REASON_FULL)

    def test_bekor_qilingan_invoice_tolansa_etibor_kerak(self):
        application, invoice = self.approved()
        admission.reject(application, self.admin, "Hujjat mos emas")
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "cancelled")
        invoices.mark_paid(invoice, "billing_webhook")
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.needs_attention), ("paid", True))
        self.assertFalse(Enrollment.objects.exists())

    def test_muddati_otsa_ariza_rad_va_qayta_topshirish(self):
        application, invoice = self.approved()
        Invoice.objects.filter(pk=invoice.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(invoices.expire_overdue(), 1)
        invoice.refresh_from_db(), application.refresh_from_db()
        self.assertEqual((invoice.status, application.status), ("expired", "rejected"))
        self.assertEqual(application.reject_reason, invoices.REASON_EXPIRED)
        again = admission.submit(application.candidate, self.group.id)
        self.assertEqual(again.status, "pending")

    def test_qabul_yopilsa(self):
        paid_app, paid_inv = self.approved()
        invoices.mark_paid(paid_inv, "test")
        unpaid_app, unpaid_inv = self.approved(group=make_group(self.course, title="Boshqa"))
        pending = Application.objects.create(candidate=candidate(), group=self.group)
        later = timezone.now() + timedelta(days=11)            # make_group: qabul 10 kundan keyin yopiladi
        self.assertEqual(invoices.close_finished_groups(now=later), 2)
        for obj in (paid_app, unpaid_app, pending, unpaid_inv):
            obj.refresh_from_db()
        self.assertEqual((paid_app.status, unpaid_app.status, pending.status), ("approved", "rejected", "rejected"))
        self.assertEqual(pending.reject_reason, invoices.REASON_CLOSED)
        self.assertEqual(unpaid_inv.status, "cancelled")
        self.assertEqual(invoices.close_finished_groups(now=later), 0)

    def test_billing_tekshiruvi(self):
        _, first = self.approved()
        _, second = self.approved()
        with mock.patch.object(billing, "is_paid", side_effect=lambda number: number == first.number):
            self.assertEqual(invoices.check_pending(), (1, 1, 0))
        with mock.patch.object(billing, "is_paid", side_effect=IntegrationUnavailable("x")):
            self.assertEqual(invoices.check_pending(), (0, 0, 1))

    def test_yaqinda_bekor_qilinganlar_ham_tekshiriladi(self):
        application, invoice = self.approved()
        admission.reject(application, self.admin, "Sabab")
        with mock.patch.object(billing, "is_paid", return_value=True):
            self.assertEqual(invoices.check_pending()[0], 1)
        invoice.refresh_from_db()
        self.assertTrue(invoice.needs_attention)

    def test_cron_buyrugi(self):
        self.approved()
        out = io.StringIO()
        call_command("process_payments", stdout=out)
        self.assertIn("kutilmoqda: 1", out.getvalue())     # mock: billing doim "to'lanmagan"
        self.assertIn("to'landi: 0", out.getvalue())


class PaymentApiTests(Base):
    def test_royxat_va_bitta(self):
        application, invoice = self.approved()
        client = client_for(application.candidate)
        body = client.get("/api/v1/payments").json()
        self.assertEqual(len(body), 1)
        item = body[0]
        self.assertEqual((item["status"], item["amount"], item["number"], item["course"]),
                         ("due", 1_500_000, invoice.number, self.course.title))
        self.assertEqual(item["payUrl"], "https://edu.ilmiymarkaz.uz")   # mock — vaqtincha sayt manzili
        self.assertIn(invoice.number, item["note"])
        self.assertEqual(client.get(f"/api/v1/payments/{invoice.id}").json()["id"], str(invoice.id))

    def test_pay_url_haqiqiy_billingdan(self):
        _, invoice = self.approved()
        invoice.pay_url = "https://pay.example.uz/i/1"
        invoice.save()
        client = client_for(invoice.user)
        self.assertEqual(client.get("/api/v1/payments").json()[0]["payUrl"], "https://pay.example.uz/i/1")
        invoice.pay_url = ""
        invoice.save()
        with override_settings(INTEGRATION_MODE="real"):                  # real billing bermasa — null
            self.assertIsNone(client.get("/api/v1/payments").json()[0]["payUrl"])
        invoices.mark_paid(invoice, "test")
        self.assertIsNone(client.get("/api/v1/payments").json()[0]["payUrl"])   # to'langan — tugma yo'q

    def test_begona_invoice_korinmaydi(self):
        _, invoice = self.approved()
        other = client_for(candidate())
        self.assertEqual(other.get("/api/v1/payments").json(), [])
        self.assertEqual(other.get(f"/api/v1/payments/{invoice.id}").status_code, 404)
        self.assertEqual(other.get("/api/v1/payments/abc").status_code, 404)
        self.assertEqual(APIClient().get("/api/v1/payments").status_code, 401)

    def test_mock_tolov(self):
        application, invoice = self.approved()
        client = client_for(application.candidate)
        url = f"/api/v1/payments/{invoice.id}/mock-pay"
        self.assertEqual(client.post(url).status_code, 404)            # DEBUG=False
        with self.settings(DEBUG=True):
            res = client.post(url)
        self.assertEqual((res.status_code, res.json()["status"]), (200, "paid"))
        self.assertEqual(res.json()["method"], "Onlayn to'lov (billing)")
        groups = APIClient().get(f"/api/v1/courses/{self.course.id}/groups").json()
        self.assertEqual(groups[0]["seatsLeft"], 1)
        app = client.get("/api/v1/applications").json()[0]
        self.assertTrue(app["paid"])
        with self.settings(DEBUG=True, INTEGRATION_MODE="real"):
            self.assertEqual(client.post(url).status_code, 404)


@override_settings(BILLING_WEBHOOK_TOKEN="hook-secret")
class WebhookTests(Base):
    url = "/api/v1/payments/billing/webhook"

    def post(self, body, token="hook-secret"):
        client = APIClient()
        if token:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client.post(self.url, body, format="json")

    def test_token(self):
        self.assertEqual(self.post({}, token=None).status_code, 403)
        self.assertEqual(self.post({}, token="xato").status_code, 403)
        with self.settings(BILLING_WEBHOOK_TOKEN=""):
            self.assertEqual(self.post({}).status_code, 403)

    def test_tolov(self):
        _, invoice = self.approved()
        self.assertEqual(self.post({"data": {"serial": "000", "status": "PAID"}}).status_code, 404)
        self.assertEqual(self.post({"data": {"serial": invoice.number, "status": "CREATED"}}).json(),
                         {"status": "ignored"})
        res = self.post({"data": {"serial": invoice.number, "status": "PAID", "payments": []}})
        self.assertEqual((res.status_code, res.json()), (200, {"status": "ok"}))
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.paid_source), ("paid", "billing_webhook"))
        self.assertTrue(Enrollment.objects.exists())


class FakeResponse:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


@override_settings(INTEGRATION_MODE="real", BILLING_URL="https://billing.example.uz/api/", BILLING_LOGIN="l",
                   BILLING_PASSWORD="p", BILLING_SERVICE_ID="77", BILLING_CHECK_TOKEN="c")
class BillingClientTests(TestCase):
    def setUp(self):
        cache.clear()

    def create(self):
        return billing.create_invoice(passport_series="AB", passport_number="1234567", pinfl="30101900000017",
                                      phone="998901112233", amount=1500000, note="Sinov")

    def test_invoice_yaratish_va_token_keshi(self):
        login = FakeResponse({"access_token": "tok", "access_expires_at": "2099-01-01T00:00:00+00:00"})
        created = FakeResponse({"status": 1, "data": {"invoice": 123456789012, "id": 55, "url": "https://pay.example.uz/1"}})
        with mock.patch.object(billing.requests, "post", side_effect=[login, created, created]) as post:
            result = self.create()
            self.create()
        self.assertEqual(result, billing.CreatedInvoice("123456789012", "55", "https://pay.example.uz/1"))
        self.assertEqual(post.call_count, 3)                      # login faqat bir marta
        payload = post.call_args.kwargs["json"]
        self.assertEqual((payload["service_id"], payload["imie"], payload["amount"]), ("77", "30101900000017", 1500000))
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer tok"})

    def test_rad_va_tarmoq_xatosi(self):
        cache.set(billing.TOKEN_CACHE_KEY, "tok")
        with mock.patch.object(billing.requests, "post", return_value=FakeResponse({"status": 0, "message": "yo'q"})):
            with self.assertRaises(IntegrationError):
                self.create()
        with mock.patch.object(billing.requests, "post", side_effect=requests.ConnectionError("x")):
            with self.assertRaises(IntegrationUnavailable):
                self.create()
        with mock.patch.object(billing.requests, "post", return_value=FakeResponse({}, status=401)):
            with self.assertRaises(IntegrationUnavailable):
                self.create()
        self.assertIsNone(cache.get(billing.TOKEN_CACHE_KEY))     # 401 — token tashlandi

    def test_sozlanmagan(self):
        with self.settings(BILLING_URL=""):
            with self.assertRaises(IntegrationUnavailable):
                self.create()

    def test_holat(self):
        with mock.patch.object(billing.requests, "get", return_value=FakeResponse({"status": "PAID"})) as get:
            self.assertTrue(billing.is_paid("123"))
        self.assertTrue(get.call_args.args[0].endswith("/invoice/123"))
        self.assertTrue(get.call_args.kwargs["headers"]["Authorization"].startswith("Basic "))
        with mock.patch.object(billing.requests, "get", return_value=FakeResponse({"status": "CREATED"})):
            self.assertFalse(billing.is_paid("123"))
        with mock.patch.object(billing.requests, "get", side_effect=requests.Timeout()):
            with self.assertRaises(IntegrationUnavailable):
                billing.is_paid("123")


class AdminTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.application, self.invoice = self.approved()

    def test_sahifalar(self):
        for url in ("/admin/payments/invoice/", f"/admin/payments/invoice/{self.invoice.pk}/change/",
                    f"/admin/admissions/application/{self.application.pk}/change/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def action(self, name):
        res = self.client.post("/admin/payments/invoice/", {"action": name, "_selected_action": [self.invoice.pk]},
                               follow=True)
        return " ".join(str(m) for m in res.context["messages"])

    def test_qolda_tolangan(self):
        self.assertIn("To'langan deb belgilandi: 1.", self.action("mark_paid_manually"))
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.paid_source, "admin:998930000001")

    def test_billingdan_tekshirish_va_qayta_ochish(self):
        with mock.patch.object(billing, "is_paid", return_value=True):
            self.assertIn("To'landi: 1", self.action("check_in_billing"))
        Invoice.objects.filter(pk=self.invoice.pk).update(status=InvoiceStatus.PENDING, number=None, paid_at=None)
        self.assertIn("Ochildi: 1.", self.action("open_in_billing"))

    def test_tasdiqlashda_invoice_ham(self):
        app = Application.objects.create(candidate=candidate(), group=self.group)
        self.client.post("/admin/admissions/application/", {"action": "approve_selected", "_selected_action": [app.pk]})
        self.assertEqual(app.invoices.count(), 1)
        self.assertEqual(Application.objects.get(pk=app.pk).status, ApplicationStatus.APPROVED)
