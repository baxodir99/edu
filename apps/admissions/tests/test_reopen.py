"""Joy qayta ochilishi: "Qayta to'lov olish" va "joy ochildi" SMS.

Qoida (foydalanuvchi, 2026-12-12): to'laganlar = o'rin bo'lsa qolganlar avtomatik
yopiladi; admin o'rin qo'shsa yoki qabul muddatini uzaytirsa, ilgari tasdiqlangan
talabalar admin qayta tasdiqlamasdan yangi invoice oladi, joy kim birinchi to'lasa.
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.common.tests.helpers import PASSWORD, client_for, make_candidate
from apps.courses.tests.factories import make_course
from apps.integrations import sms
from apps.integrations.base import IntegrationError
from apps.learning.models import Enrollment
from apps.payments.models import InvoiceStatus
from apps.payments.services import invoices

from ..models import Application, ApplicationStatus, CloseReason
from ..services import applications as service
from .factories import make_group

_seq = iter(range(10, 99))


def candidate():
    n = next(_seq)
    return make_candidate(phone=f"9989022200{n}", pinfl=f"302019000000{n}")


class ReopenTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(phone="998930000002", password=PASSWORD)
        self.group = make_group(make_course(), capacity=1)

    def approved(self, user=None):
        application = Application.objects.create(candidate=user or candidate(), group=self.group)
        service.approve(application, self.admin)
        return application

    def fill_group(self):
        """Ikkita tasdiqlangan; birinchisi to'laydi → ikkinchisi "joy to'ldi" bilan yopiladi."""
        payer, waiting = self.approved(), self.approved()
        invoices.mark_paid(payer.invoices.get(), "test")
        waiting.refresh_from_db()
        return payer, waiting

    def grow(self, capacity=None, closes_at=None):
        old = (self.group.capacity, self.group.admission_closes_at)
        if capacity:
            self.group.capacity = capacity
        if closes_at:
            self.group.admission_closes_at = closes_at
        self.group.save()
        with mock.patch.object(sms, "send") as send:
            sent = service.group_changed(self.group, *old)
        return sent, send

    def test_joy_tolsa_tasdiqlangan_yopiladi_lekin_huquqi_saqlanadi(self):
        _, waiting = self.fill_group()
        self.assertEqual(waiting.status, ApplicationStatus.REJECTED)
        self.assertEqual(waiting.closed_reason, CloseReason.FULL)
        self.assertIsNotNone(waiting.approved_at)
        self.assertEqual(service.reinvoice_blocker(waiting)[0], "group_full")   # joy hali yo'q

    def test_orin_qoshilsa_sms_va_qayta_tolov(self):
        _, waiting = self.fill_group()
        sent, send = self.grow(capacity=2)
        self.assertEqual(sent, 1)
        self.assertEqual(send.call_args.args[0], waiting.candidate.phone)
        self.assertIn("joy ochildi", send.call_args.args[1])

        client = client_for(waiting.candidate)
        item = client.get("/api/v1/applications").json()[0]
        self.assertTrue(item["canReinvoice"])
        self.assertIn("Qayta to'lov olish", item["note"])

        res = client.post(f"/api/v1/applications/{waiting.pk}/reinvoice")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((res.json()["status"], res.json()["canReinvoice"]), ("approved", False))
        # eski (bekor qilingan) invoice tarixda qoladi, yangisi kutilmoqda
        statuses = sorted(waiting.invoices.values_list("status", flat=True))
        self.assertEqual(statuses, [InvoiceStatus.CANCELLED, InvoiceStatus.PENDING])

        invoices.mark_paid(waiting.invoices.get(status=InvoiceStatus.PENDING), "test")
        self.assertTrue(Enrollment.objects.filter(user=waiting.candidate, group=self.group).exists())

        # ikkinchi marta bosib bo'lmaydi
        again = client.post(f"/api/v1/applications/{waiting.pk}/reinvoice")
        self.assertEqual(again.json()["error"]["code"], "REINVOICE_NOT_ALLOWED")

    def test_kim_birinchi_tolasa_joy_shuniki(self):
        payer = self.approved()
        first, second = self.approved(), self.approved()
        invoices.mark_paid(payer.invoices.get(), "test")
        self.grow(capacity=2)
        for application in (first, second):
            service.reinvoice(application.candidate, application.pk)
        invoices.mark_paid(second.invoices.get(status=InvoiceStatus.PENDING), "test")
        first.refresh_from_db()
        self.assertEqual((first.status, first.closed_reason), (ApplicationStatus.REJECTED, CloseReason.FULL))
        self.assertEqual(Enrollment.objects.filter(group=self.group).count(), 2)

    def test_admin_rad_etgani_qayta_ololmaydi(self):
        application = self.approved()
        service.reject(application, self.admin, "Hujjat noto'g'ri.")
        self.grow(capacity=5)
        res = client_for(application.candidate).post(f"/api/v1/applications/{application.pk}/reinvoice")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "REINVOICE_NOT_ALLOWED"))
        self.assertFalse(client_for(application.candidate).get("/api/v1/applications").json()[0]["canReinvoice"])

    def test_tasdiqlanmagan_ariza_yangi_ariza_topshiradi(self):
        payer = self.approved()
        pending = Application.objects.create(candidate=candidate(), group=self.group)
        invoices.mark_paid(payer.invoices.get(), "test")
        pending.refresh_from_db()
        self.assertEqual(pending.closed_reason, CloseReason.FULL)
        sent, _ = self.grow(capacity=2)
        self.assertEqual(sent, 0)                       # tasdiqlanmagan — SMS yo'q
        self.assertEqual(service.reinvoice_blocker(pending)[0], "reinvoice_not_allowed")
        # lekin yangi ariza topshira oladi
        res = client_for(pending.candidate).post("/api/v1/applications", {"groupId": str(self.group.pk)},
                                                 format="json")
        self.assertEqual(res.status_code, 201, res.content)

    def test_qabul_muddati_tugagan_bolsa_uzaytiriladi(self):
        application = self.approved()
        self.group.admission_closes_at = timezone.now() - timedelta(minutes=1)
        self.group.save()
        invoices.close_finished_groups()
        application.refresh_from_db()
        self.assertEqual(application.closed_reason, CloseReason.CLOSED)

        sent, _ = self.grow(capacity=3)                 # o'rin qo'shildi, lekin muddat o'tgan
        self.assertEqual(sent, 0)
        self.assertEqual(service.reinvoice_blocker(application)[0], "admission_closed")

        sent, _ = self.grow(closes_at=timezone.now() + timedelta(days=5))
        self.assertEqual(sent, 1)
        service.reinvoice(application.candidate, application.pk)
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.APPROVED)

    def test_tolov_muddati_otgani_ham_qayta_oladi(self):
        application = self.approved()
        invoices.expire_overdue(now=timezone.now() + timedelta(days=31))
        application.refresh_from_db()
        self.assertEqual(application.closed_reason, CloseReason.EXPIRED)
        self.assertTrue(service.can_reinvoice(application))   # qabul ochiq, joy bor

    def test_ozgarish_bolmasa_sms_ketmaydi(self):
        self.fill_group()
        sent, send = self.grow()
        self.assertEqual(sent, 0)
        send.assert_not_called()

    def test_sms_xatosi_qolganlarini_toxtatmaydi(self):
        self.group.capacity = 2
        self.group.save()
        payer, a, b, c = self.approved(), self.approved(), self.approved(), self.approved()
        invoices.mark_paid(payer.invoices.get(), "test")
        invoices.mark_paid(a.invoices.get(), "test")      # 2/2 → b va c yopiladi
        with mock.patch.object(sms, "send", side_effect=[IntegrationError("x"), None]) as send:
            self.group.capacity = 3
            self.group.save()
            self.assertEqual(service.group_changed(self.group, 2, self.group.admission_closes_at), 1)
        self.assertEqual(send.call_count, 2)

    def test_boshqaning_arizasi_va_notogri_id(self):
        _, waiting = self.fill_group()
        self.grow(capacity=2)
        stranger = client_for(candidate())
        self.assertEqual(stranger.post(f"/api/v1/applications/{waiting.pk}/reinvoice").status_code, 404)
        self.assertEqual(stranger.post("/api/v1/applications/abc/reinvoice").status_code, 404)

    def test_boshqa_faol_arizasi_bolsa(self):
        _, waiting = self.fill_group()
        other_group = make_group(self.group.course, title="Boshqa guruh")
        Application.objects.create(candidate=waiting.candidate, group=other_group)
        self.grow(capacity=2)
        self.assertEqual(service.reinvoice_blocker(waiting)[0], "already_applied")


class GroupAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(phone="998930000003", password=PASSWORD)
        self.client.force_login(self.admin)
        self.group = make_group(make_course(), capacity=1)

    def test_orin_qoshilganda_admin_sms_yuboradi(self):
        application = Application.objects.create(candidate=candidate(), group=self.group)
        service.approve(application, self.admin)
        payer = Application.objects.create(candidate=candidate(), group=self.group)
        service.approve(payer, self.admin)
        invoices.mark_paid(payer.invoices.get(), "test")

        url = f"/admin/admissions/coursegroup/{self.group.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        form = page.context["adminform"].form
        data = {name: form[name].value() for name in form.fields}
        data.update({
            "capacity": 2, "mentors": [],
            "starts_on": self.group.starts_on, "ends_on": self.group.ends_on,
            "admission_opens_at_0": timezone.localtime(self.group.admission_opens_at).strftime("%Y-%m-%d"),
            "admission_opens_at_1": timezone.localtime(self.group.admission_opens_at).strftime("%H:%M:%S"),
            "admission_closes_at_0": timezone.localtime(self.group.admission_closes_at).strftime("%Y-%m-%d"),
            "admission_closes_at_1": timezone.localtime(self.group.admission_closes_at).strftime("%H:%M:%S"),
            "live_sessions-TOTAL_FORMS": 0, "live_sessions-INITIAL_FORMS": 0,
        })
        data.pop("admission_opens_at", None)
        data.pop("admission_closes_at", None)
        with mock.patch.object(sms, "send") as send:
            res = self.client.post(url, data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.group.refresh_from_db()
        self.assertEqual(self.group.capacity, 2, res.context.get("errors") if res.context else res.content[:500])
        send.assert_called_once()
        self.assertContains(res, "SMS yuborildi: 1")
