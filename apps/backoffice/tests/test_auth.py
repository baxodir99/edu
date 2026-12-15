"""Admin panelga kirish: email kod, parol, tokenlar (6 soatlik sessiya), talaba tokeni bilan farqi."""
import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.common.tests.helpers import PASSWORD, CacheClearMixin, client_for, make_candidate, make_staff
from apps.staff.models import AuditLog
from apps.staff.services import auth as staff_auth

API = "/api/admin/v1"
EMAIL = "xodim@edu.test"


def admin_client(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {staff_auth.issue_tokens(user)['access']}")
    return client


def code_from_mail():
    return re.search(r"Kirish kodi: (\d{6})", mail.outbox[-1].body).group(1)


class EmailCodeTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff(phone="998935550001", role="Moderator", email=EMAIL)
        self.client = APIClient()

    def send(self, email=EMAIL):
        return self.client.post(f"{API}/auth/email/send", {"email": email}, format="json")

    def verify(self, session_id, code, email=EMAIL):
        return self.client.post(f"{API}/auth/email/verify",
                                {"sessionId": session_id, "email": email, "code": code}, format="json")

    def test_email_kod_bilan_kirish(self):
        sent = self.send(EMAIL.upper())                 # katta-kichik harf farqi yo'q
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(set(sent.json()), {"sessionId", "expiresIn", "retryAfter"})
        self.assertEqual(mail.outbox[-1].to, [EMAIL])
        body = self.verify(sent.json()["sessionId"], code_from_mail()).json()
        self.assertEqual(body["user"]["role"]["name"], "Moderator")
        self.assertFalse(body["user"]["superAdmin"])
        self.assertIn("applications.update", body["user"]["permissions"])
        self.assertEqual(body["user"]["mentorGroupIds"], [])
        self.assertEqual(AccessToken(body["access"])["scope"], "admin")
        self.assertTrue(AuditLog.objects.filter(action="auth.login", actor=self.staff).exists())
        # kod bir martalik
        self.assertEqual(self.verify(sent.json()["sessionId"], code_from_mail()).status_code, 400)

    def test_notanish_email_javobi_bir_xil_xat_ketmaydi(self):
        sent = self.send("begona@edu.test")
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.verify(sent.json()["sessionId"], "000000", "begona@edu.test").json()["error"]["code"],
                         "INVALID_CODE")

    def test_talaba_emailiga_kod_ketmaydi(self):
        make_candidate(email="talaba@edu.test")
        self.send("talaba@edu.test")
        self.assertEqual(len(mail.outbox), 0)

    def test_notogri_kod_3_marta(self):
        session = self.send().json()["sessionId"]
        lefts = [self.verify(session, "111111").json()["error"]["details"]["attemptsLeft"] for _ in range(3)]
        self.assertEqual(lefts, [2, 1, 0])
        self.assertEqual(self.verify(session, code_from_mail()).status_code, 400)   # to'g'ri kod ham endi o'tmaydi

    def test_qayta_yuborish_60_soniyadan_keyin(self):
        self.send()
        again = self.send()
        self.assertEqual(again.status_code, 429)
        self.assertIn("retryAfter", again.json()["error"]["details"])

    def test_bloklangan_xodim(self):
        session = self.send().json()["sessionId"]
        self.staff.is_active = False
        self.staff.save()
        self.assertEqual(self.verify(session, code_from_mail()).status_code, 400)


class PasswordAndTokenTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff(email=EMAIL)
        self.client = APIClient()

    def login(self, login, password=PASSWORD):
        return self.client.post(f"{API}/auth/login", {"login": login, "password": password}, format="json")

    def test_telefon_yoki_email_bilan(self):
        for login in (self.staff.phone, EMAIL):
            self.assertEqual(self.login(login).status_code, 200, login)
        self.assertTrue(self.login(EMAIL).json()["user"]["superAdmin"])
        self.assertEqual(self.login(EMAIL).json()["user"]["mentorGroupIds"], [])

    def test_notogri_parol_va_talaba(self):
        self.assertEqual(self.login(EMAIL, "xato").json()["error"]["code"], "INVALID_CREDENTIALS")
        candidate = make_candidate()
        self.assertEqual(self.login(candidate.phone).json()["error"]["code"], "INVALID_CREDENTIALS")

    def test_sessiya_6_soat_refresh_uzaytirmaydi(self):
        tokens = self.login(EMAIL).json()
        old = RefreshToken(tokens["refresh"])
        self.assertEqual(timedelta(seconds=old["exp"] - old["iat"]), timedelta(hours=6))
        access = AccessToken(tokens["access"])
        self.assertEqual(timedelta(seconds=access["exp"] - access["iat"]), timedelta(minutes=15))

        new = self.client.post(f"{API}/auth/refresh", {"refresh": tokens["refresh"]}, format="json").json()
        self.assertEqual(RefreshToken(new["refresh"])["exp"], old["exp"])
        self.assertLessEqual(AccessToken(new["access"])["exp"], old["exp"])
        # eski refresh endi yaroqsiz (rotatsiya)
        again = self.client.post(f"{API}/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(again.status_code, 401)

    def test_chiqish(self):
        tokens = self.login(EMAIL).json()
        self.assertEqual(self.client.post(f"{API}/auth/logout", {"refresh": tokens["refresh"]},
                                          format="json").status_code, 204)
        self.assertEqual(self.client.post(f"{API}/auth/refresh", {"refresh": tokens["refresh"]},
                                          format="json").status_code, 401)

    def test_talaba_va_admin_tokenlari_aralashmaydi(self):
        candidate = make_candidate()
        self.assertEqual(client_for(candidate).get(f"{API}/me").status_code, 403)
        self.assertEqual(client_for(self.staff).get(f"{API}/me").status_code, 403)   # talaba API tokeni
        admin_refresh = self.login(EMAIL).json()["refresh"]
        self.assertEqual(self.client.post("/api/v1/auth/refresh", {"refresh": admin_refresh},
                                          format="json").status_code, 401)
        candidate_refresh = str(RefreshToken.for_user(candidate))
        self.assertEqual(self.client.post(f"{API}/auth/refresh", {"refresh": candidate_refresh},
                                          format="json").status_code, 401)

    def test_tokensiz(self):
        self.assertEqual(self.client.get(f"{API}/me").status_code, 401)
