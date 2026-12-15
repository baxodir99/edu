"""Akkaunt API: docs/API.md "1-bosqich" bo'limidagi shakl va qoidalar."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import CitizenProfile, Kind, User
from apps.authentication.models import PhoneCode
from apps.common.tests.helpers import (
    PASSPORT, PASSWORD, PHONE, PINFL, CacheClearMixin, captcha, client_for, make_candidate, make_mentor, make_staff,
)
from apps.integrations.base import IntegrationUnavailable

CODE = "123456"


@override_settings(VERIFICATION_TEST_CODE=CODE)
class RegisterFlowTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def send_code(self, phone=PHONE, purpose="register"):
        return self.client.post("/api/v1/auth/sms/send",
                                {"phone": phone, "purpose": purpose, **captcha(self.client)},
                                format="json")

    def register(self, **overrides):
        session = self.send_code().json()["smsSessionId"]
        body = {"pinfl": PINFL, "passport": "ab 1234567", "phone": PHONE, "email": "a@test.uz",
                "password": PASSWORD, "smsSessionId": session, "smsCode": CODE}
        body.update(overrides)
        return self.client.post("/api/v1/auth/register", body, format="json")

    def test_toliq_oqim(self):
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": PASSPORT},
                               format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.json()), {"name", "address"})
        self.assertIsNone(res.json()["address"])

        res = self.register()
        self.assertEqual(res.status_code, 201, res.json())
        body = res.json()
        self.assertEqual(set(body), {"user", "access", "refresh"})
        self.assertEqual(set(body["user"]), {"id", "name", "phone", "email"})
        self.assertEqual(body["user"]["phone"], PHONE)

        user = User.objects.get(phone=PHONE)
        self.assertEqual((user.kind, user.role), (Kind.CANDIDATE, None))
        self.assertFalse(user.is_staff)
        self.assertEqual(user.citizen.pinfl, PINFL)
        self.assertEqual(user.citizen.passport_series, "AB")
        self.assertEqual(user.full_name, body["user"]["name"])

        me = self.client.get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {body['access']}")
        self.assertEqual(me.json()["id"], body["user"]["id"])

    def test_ism_clientdan_olinmaydi(self):
        res = self.register(name="BOSHQA ODAM")
        self.assertNotEqual(res.json()["user"]["name"], "BOSHQA ODAM")

    def test_notogri_kod(self):
        res = self.register(smsCode="000001")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "INVALID_CODE")
        self.assertIn("smsCode", res.json()["error"]["details"]["fields"])
        self.assertEqual(res.json()["error"]["details"]["attemptsLeft"], 4)
        self.assertFalse(User.objects.exists())

    def test_kod_bir_marta_va_5_urinish(self):
        session = self.send_code().json()["smsSessionId"]
        for _ in range(5):
            self.register_with(session, "999999")
        res = self.register_with(session, CODE)  # to'g'ri kod ham endi o'tmaydi
        self.assertEqual(res.json()["error"]["code"], "INVALID_CODE")

    def register_with(self, session, code):
        return self.client.post("/api/v1/auth/register", {
            "pinfl": PINFL, "passport": PASSPORT, "phone": PHONE, "email": "a@test.uz",
            "password": PASSWORD, "smsSessionId": session, "smsCode": code}, format="json")

    def test_kod_muddati_tugagan(self):
        session = self.send_code().json()["smsSessionId"]
        PhoneCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.register_with(session, CODE).json()["error"]["code"], "INVALID_CODE")

    def test_kod_boshqa_raqamga_yaramaydi(self):
        session = self.send_code(phone="998935550000").json()["smsSessionId"]
        self.assertEqual(self.register_with(session, CODE).json()["error"]["code"], "INVALID_CODE")

    def test_parol_siyosati(self):
        res = self.register(password="oddiyparol")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "VALIDATION_ERROR")
        self.assertIn("password", res.json()["error"]["details"]["fields"])

    def test_jshshir_band(self):
        make_candidate(phone="998935550000")
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": PASSPORT},
                               format="json")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "ALREADY_REGISTERED"))

    def test_raqam_band_kod_yuborilmaydi(self):
        make_candidate(pinfl="30101900000025")
        res = self.send_code()
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "PHONE_TAKEN"))

    def test_iiv_topmadi_va_ishlamayapti(self):
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": "XX1234567"},
                               format="json")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (400, "CITIZEN_NOT_FOUND"))
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": "ZZ1234567"},
                               format="json")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (503, "SERVICE_UNAVAILABLE"))

    def test_notogri_format(self):
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": "123", "passport": "A1"},
                               format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.json()["error"]["details"]["fields"]), {"pinfl", "passport"})

    def test_iiv_natijasi_keshlanadi(self):
        with mock.patch("apps.authentication.services.citizen.iiv.lookup",
                        wraps=__import__("apps.integrations.iiv", fromlist=["lookup"]).lookup) as spy:
            self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": PASSPORT},
                             format="json")
            self.register()
        self.assertEqual(spy.call_count, 1)

    def test_iiv_ip_limiti(self):
        for i in range(10):
            self.client.post("/api/v1/auth/citizen",
                             {"pinfl": f"3010190000{i:04d}", "passport": PASSPORT}, format="json")
        res = self.client.post("/api/v1/auth/citizen", {"pinfl": PINFL, "passport": PASSPORT},
                               format="json")
        self.assertEqual(res.status_code, 429)
        self.assertGreater(res.json()["error"]["details"]["retryAfter"], 0)


@override_settings(VERIFICATION_TEST_CODE=CODE)
class SmsSendTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def send(self, phone=PHONE, purpose="register", **extra):
        body = {"phone": phone, "purpose": purpose, **captcha(self.client), **extra}
        return self.client.post("/api/v1/auth/sms/send", body, format="json")

    def test_shakl(self):
        res = self.send(phone="+998 (90) 111-22-33")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.json()), {"smsSessionId", "expiresIn", "retryAfter"})
        self.assertEqual(PhoneCode.objects.get().phone, PHONE)

    def test_captcha_shart_va_bir_martalik(self):
        res = self.client.post("/api/v1/auth/sms/send", {"phone": PHONE, "purpose": "register",
                               "captchaId": "soxta", "captchaAnswer": "1"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "INVALID_CAPTCHA")
        solved = captcha(self.client)
        self.client.post("/api/v1/auth/sms/send", {"phone": PHONE, "purpose": "register", **solved},
                         format="json")
        again = self.client.post("/api/v1/auth/sms/send",
                                 {"phone": "998935550000", "purpose": "register", **solved},
                                 format="json")
        self.assertEqual(again.json()["error"]["code"], "INVALID_CAPTCHA")

    def test_qayta_yuborish_60_soniyadan_keyin(self):
        self.send()
        res = self.send()
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (429, "TOO_MANY_ATTEMPTS"))
        self.assertLessEqual(res.json()["error"]["details"]["retryAfter"], 61)
        PhoneCode.objects.update(created_at=timezone.now() - timedelta(seconds=61))
        self.assertEqual(self.send().status_code, 200)

    def test_soatiga_5_ta(self):
        for _ in range(5):
            self.send()
            PhoneCode.objects.update(created_at=timezone.now() - timedelta(seconds=61))
        self.assertEqual(self.send().status_code, 429)

    def test_parol_tiklashda_notanish_raqamga_sms_ketmaydi(self):
        with mock.patch("apps.authentication.services.phone_codes.sms.send") as send:
            res = self.send(purpose="reset_password")
        self.assertEqual(res.status_code, 200)  # javob bir xil
        send.assert_not_called()
        self.assertFalse(PhoneCode.objects.get().sent)

    def test_sms_ketmasa_503(self):
        with mock.patch("apps.authentication.services.phone_codes.sms.send",
                        side_effect=IntegrationUnavailable("x")):
            res = self.send()
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (503, "SERVICE_UNAVAILABLE"))
        # Ketmagan SMS qayta so'rashni kuttirmaydi
        self.assertEqual(self.send().status_code, 200)

    @override_settings(VERIFICATION_TEST_CODE="")
    def test_kod_tasodifiy_va_saqlanmaydi(self):
        with mock.patch("apps.authentication.services.phone_codes.sms.send") as send:
            self.send()
        text = send.call_args[0][1]
        code = "".join(ch for ch in text if ch.isdigit())
        self.assertEqual(len(code), 6)
        self.assertNotIn(code, PhoneCode.objects.get().code_hash)


class LoginTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.user = make_candidate()

    def login(self, phone=PHONE, password=PASSWORD):
        return self.client.post("/api/v1/auth/login",
                                {"phone": phone, "password": password, **captcha(self.client)},
                                format="json")

    def test_kirish(self):
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["user"]["phone"], PHONE)

    def test_notogri_parol_bir_xil_xato(self):
        wrong_password = self.login(password="Notogri#1").json()
        wrong_phone = self.login(phone="998935550000").json()
        self.assertEqual(wrong_password["error"]["code"], "INVALID_CREDENTIALS")
        self.assertEqual(wrong_password, wrong_phone)

    def test_5_ta_xatodan_keyin_bloklanadi(self):
        for _ in range(5):
            self.login(password="Notogri#1")
        res = self.login()  # to'g'ri parol ham o'tmaydi
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (429, "TOO_MANY_ATTEMPTS"))
        self.assertIn("retryAfter", res.json()["error"]["details"])

    def test_xodim_va_nofaol_kira_olmaydi(self):
        make_staff()
        self.assertEqual(self.login(phone="998935556677").json()["error"]["code"], "INVALID_CREDENTIALS")
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().json()["error"]["code"], "INVALID_CREDENTIALS")

    def test_captcha_shart(self):
        res = self.client.post("/api/v1/auth/login", {"phone": PHONE, "password": PASSWORD,
                               "captchaId": "x", "captchaAnswer": "1"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "INVALID_CAPTCHA")


class TokenTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.user = make_candidate()
        res = self.client.post("/api/v1/auth/login",
                               {"phone": PHONE, "password": PASSWORD, **captcha(self.client)},
                               format="json")
        self.tokens = res.json()

    def test_refresh_aylanadi(self):
        res = self.client.post("/api/v1/auth/refresh", {"refresh": self.tokens["refresh"]},
                               format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.json()), {"access", "refresh"})
        old = self.client.post("/api/v1/auth/refresh", {"refresh": self.tokens["refresh"]},
                               format="json")
        self.assertEqual((old.status_code, old.json()["error"]["code"]), (401, "TOKEN_NOT_VALID"))

    def test_logout(self):
        res = self.client.post("/api/v1/auth/logout", {"refresh": self.tokens["refresh"]},
                               format="json")
        self.assertEqual(res.status_code, 204)
        again = self.client.post("/api/v1/auth/refresh", {"refresh": self.tokens["refresh"]},
                                 format="json")
        self.assertEqual(again.status_code, 401)

    def test_tokensiz_401(self):
        res = APIClient().get("/api/v1/me")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()["error"]["code"], "NOT_AUTHENTICATED")
        res = APIClient().get("/api/v1/me", HTTP_AUTHORIZATION="Bearer soxta")
        self.assertEqual(res.json()["error"]["code"], "TOKEN_NOT_VALID")


@override_settings(VERIFICATION_TEST_CODE=CODE)
class PasswordTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.user = make_candidate()

    def test_tiklash_va_eski_sessiyalar_yopiladi(self):
        from apps.authentication.services.accounts import issue_tokens

        old_refresh = issue_tokens(self.user)["refresh"]
        session = self.client.post("/api/v1/auth/sms/send", {"phone": PHONE,
                                   "purpose": "reset_password", **captcha(self.client)},
                                   format="json").json()["smsSessionId"]
        res = self.client.post("/api/v1/auth/password/reset", {
            "phone": PHONE, "smsSessionId": session, "smsCode": CODE,
            "newPassword": "Yangi#2026"}, format="json")
        self.assertEqual(res.status_code, 204)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Yangi#2026"))
        self.assertEqual(self.client.post("/api/v1/auth/refresh", {"refresh": old_refresh},
                                          format="json").status_code, 401)

    def test_registratsiya_kodi_bilan_tiklab_bolmaydi(self):
        record = PhoneCode.objects.create(phone=PHONE, purpose="register", code_hash="x",
                                          expires_at=timezone.now() + timedelta(minutes=3))
        res = self.client.post("/api/v1/auth/password/reset", {
            "phone": PHONE, "smsSessionId": str(record.id), "smsCode": CODE,
            "newPassword": "Yangi#2026"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "INVALID_CODE")

    def test_parolni_ozgartirish(self):
        client = client_for(self.user)
        bad = client.post("/api/v1/me/password", {"oldPassword": "Notogri#1",
                          "newPassword": "Yangi#2026"}, format="json")
        self.assertIn("oldPassword", bad.json()["error"]["details"]["fields"])
        res = client.post("/api/v1/me/password", {"oldPassword": PASSWORD,
                          "newPassword": "Yangi#2026"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.json()), {"user", "access", "refresh"})


class MeTests(TestCase):
    def test_faqat_email_ozgaradi(self):
        user = make_candidate()
        res = client_for(user).patch("/api/v1/me", {"email": "yangi@test.uz", "phone": "998000000000",
                                                    "name": "X"}, format="json")
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertEqual((user.email, user.phone, user.full_name),
                         ("yangi@test.uz", PHONE, "SINOVOV SINOV"))


class StaffTests(TestCase):
    def test_tur_admin_panel_ruxsatini_belgilaydi(self):
        mentor = make_mentor()
        self.assertTrue(mentor.is_staff)
        mentor.kind = Kind.CANDIDATE
        mentor.save()
        self.assertFalse(mentor.is_staff)

    def test_superuser_admin(self):
        admin = User.objects.create_superuser(phone="998930000001", password=PASSWORD)
        self.assertEqual((admin.kind, admin.is_staff), (Kind.STAFF, True))

    def test_admin_sahifalari_ochiladi(self):
        admin = User.objects.create_superuser(phone="998930000001", password=PASSWORD)
        candidate = make_candidate()
        self.client.force_login(admin)
        for url in ("/admin/", "/admin/accounts/user/", f"/admin/accounts/user/{candidate.pk}/change/",
                    "/admin/accounts/user/add/", "/admin/accounts/citizenprofile/",
                    "/admin/authentication/phonecode/"):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_citizen_profil_oz_akkauntiga_bogliq(self):
        user = make_candidate()
        self.assertEqual(CitizenProfile.objects.get().user, user)
