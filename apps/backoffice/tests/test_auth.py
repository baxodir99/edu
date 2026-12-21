"""Admin panelga kirish: parol → emailga kod (ikki bosqich), tokenlar (6 soatlik sessiya), talaba tokeni bilan farqi."""
import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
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


class TwoStepLoginTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff(phone="998935550001", role="Moderator", email=EMAIL)
        self.client = APIClient()

    def login(self, login=EMAIL, password=PASSWORD):
        return self.client.post(f"{API}/auth/login", {"login": login, "password": password}, format="json")

    def verify(self, session_id, code):
        return self.client.post(f"{API}/auth/email/verify", {"sessionId": session_id, "code": code}, format="json")

    def test_parol_keyin_email_kod(self):
        first = self.login(EMAIL.upper())                    # katta-kichik harf farqi yo'q
        self.assertEqual(first.status_code, 200, first.content)
        body = first.json()
        self.assertEqual(set(body), {"codeRequired", "sessionId", "email", "expiresIn", "retryAfter"})
        self.assertEqual((body["codeRequired"], body["email"], body["expiresIn"]), (True, "xo***@edu.test", 300))
        self.assertEqual(mail.outbox[-1].to, [EMAIL])
        self.assertFalse(AuditLog.objects.filter(action="auth.login").exists())     # hali kirmadi
        signed = self.verify(body["sessionId"], code_from_mail()).json()
        self.assertFalse(signed["codeRequired"])
        self.assertEqual(signed["user"]["role"]["name"], "Moderator")
        self.assertFalse(signed["user"]["superAdmin"])
        self.assertIn("applications.update", signed["user"]["permissions"])
        self.assertEqual(signed["user"]["mentorGroupIds"], [])
        self.assertEqual(AccessToken(signed["access"])["scope"], "admin")
        self.assertTrue(AuditLog.objects.filter(action="auth.login", actor=self.staff).exists())
        self.assertEqual(self.verify(body["sessionId"], code_from_mail()).status_code, 400)   # kod bir martalik

    def test_telefon_bilan_ham(self):
        self.assertTrue(self.login(self.staff.phone).json()["codeRequired"])

    def test_notogri_parolda_xat_ketmaydi(self):
        self.assertEqual(self.login(password="xato").json()["error"]["code"], "INVALID_CREDENTIALS")
        self.assertEqual(len(mail.outbox), 0)

    def test_emailsiz_xodim(self):
        no_email = make_staff(phone="998935550002", email="")
        res = self.login(no_email.phone)
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (403, "EMAIL_NOT_SET"))

    def test_parolsiz_email_kod_yoli_yoq(self):
        self.assertEqual(self.client.post(f"{API}/auth/email/send", {"email": EMAIL}, format="json").status_code, 404)

    def test_notogri_kod_3_marta(self):
        session = self.login().json()["sessionId"]
        lefts = [self.verify(session, "111111").json()["error"]["details"]["attemptsLeft"] for _ in range(3)]
        self.assertEqual(lefts, [2, 1, 0])
        self.assertEqual(self.verify(session, code_from_mail()).status_code, 400)   # to'g'ri kod ham endi o'tmaydi

    def test_qayta_yuborish_60_soniyadan_keyin(self):
        self.login()
        again = self.login()
        self.assertEqual(again.status_code, 429)
        self.assertIn("retryAfter", again.json()["error"]["details"])

    def test_bloklangan_xodim(self):
        session = self.login().json()["sessionId"]
        self.staff.is_active = False
        self.staff.save()
        self.assertEqual(self.verify(session, code_from_mail()).status_code, 400)

    @override_settings(ADMIN_LOGIN_EMAIL_CODE=False)
    def test_kod_ochirilgan_bolsa_darhol_kiradi(self):
        body = self.login().json()
        self.assertEqual((body["codeRequired"], body["user"]["role"]["name"]), (False, "Moderator"))
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(VERIFICATION_TEST_CODE="000000")
    def test_lokal_test_kodi(self):
        self.assertEqual(self.verify(self.login().json()["sessionId"], "000000").status_code, 200)


@override_settings(ADMIN_LOGIN_EMAIL_CODE=False)                    # token qoidalari — kodsiz kirib tekshiriladi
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
