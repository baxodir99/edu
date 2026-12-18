from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests
from django.core.checks import run_checks
from django.test import SimpleTestCase, override_settings

from apps.integrations import sms
from apps.integrations.base import IntegrationError, IntegrationUnavailable


@override_settings(INTEGRATION_MODE="real")
class RealSmsTests(SimpleTestCase):
    @mock.patch("apps.integrations.sms.requests.get")
    def test_url_operator_boyicha(self, get):
        get.return_value = mock.Mock(status_code=202, text="Accepted")
        sms.send("998901234567", "Kod: 1")
        query = parse_qs(urlparse(get.call_args[0][0]).query)
        self.assertEqual(urlparse(get.call_args[0][0]).path, "/cgi-bin/sendsms")
        self.assertEqual(query["smsc"], ["SMPPBL1"])
        self.assertEqual(query["from"], ["5102"])
        self.assertEqual(query["to"], ["998901234567"])
        self.assertEqual(query["text"], ["UZBMB.UZ Kod: 1"])

        sms.send("998977654321", "x")
        query = parse_qs(urlparse(get.call_args[0][0]).query)
        self.assertEqual((query["smsc"], query["from"]), (["SMPPUM1"], ["UZBMB"]))

    @mock.patch("apps.integrations.sms.requests.get")
    def test_xatolar_va_parol_logga_tushmaydi(self, get):
        get.return_value = mock.Mock(status_code=503, text="down")
        with self.assertRaises(IntegrationUnavailable):
            sms.send("998901234567", "x")
        get.return_value = mock.Mock(status_code=403, text="denied")
        with self.assertRaises(IntegrationError):
            sms.send("998901234567", "x")
        get.side_effect = requests.ConnectionError("http://h/?password=secret-pass")
        with self.assertLogs("apps.integrations.sms", "ERROR") as logs:
            with self.assertRaises(IntegrationUnavailable):
                sms.send("998901234567", "x")
        self.assertNotIn("secret-pass", "".join(logs.output))

    @override_settings(SMS_URL="")
    def test_sozlanmagan(self):
        with self.assertRaises(IntegrationError):
            sms.send("998901234567", "x")


class SmsHelpersTests(SimpleTestCase):
    def test_sendsms_url(self):
        for value in ("http://h:13010", "http://h:13010/", "http://h:13010/cgi-bin",
                      "http://h:13010/cgi-bin/sendsms?"):
            with self.subTest(value), override_settings(SMS_URL=value):
                self.assertEqual(sms.sendsms_url(), "http://h:13010/cgi-bin/sendsms")

    def test_local_number(self):
        self.assertEqual(sms.local_number("+998 (90) 123-45-67"), "901234567")

    @mock.patch("apps.integrations.sms.requests.get")
    def test_mock_tarmoqqa_chiqmaydi(self, get):
        with self.assertLogs("apps.integrations.sms", "INFO"):
            sms.send("998901234567", "x")
        get.assert_not_called()


class ChecksTests(SimpleTestCase):
    def ids(self):
        return {m.id for m in run_checks(tags=["integrations"])}

    @override_settings(TESTING=False, DEBUG=False, INTEGRATION_MODE="mock")
    def test_serverda_mock_xato(self):
        self.assertIn("integrations.E001", self.ids())

    @override_settings(TESTING=False, DEBUG=False, INTEGRATION_MODE="real",
                       VERIFICATION_TEST_CODE="000000")
    def test_serverda_test_kodi_ogohlantirish(self):
        self.assertEqual(self.ids(), {"integrations.W001", "integrations.W002"})

    @override_settings(TESTING=False, DEBUG=False, INTEGRATION_MODE="real", BILLING_URL="https://b.example.uz/",
                       BILLING_LOGIN="l", BILLING_PASSWORD="p", BILLING_SERVICE_ID="1", BILLING_CHECK_TOKEN="c",
                       BILLING_WEBHOOK_TOKEN="w")
    def test_billing_sozlangan(self):
        self.assertEqual(self.ids(), set())

    @override_settings(TESTING=False, DEBUG=True, INTEGRATION_MODE="mock",
                       VERIFICATION_TEST_CODE="000000")
    def test_lokalda_jim(self):
        self.assertEqual(self.ids(), set())


class DeployChecksTests(SimpleTestCase):
    def ids(self):
        return {m.id for m in run_checks(tags=["integrations"], include_deployment_checks=True)}

    @override_settings(TESTING=False, DEBUG=False, INTEGRATION_MODE="real", BACKEND_URL="", SITE_URL="",
                       CORS_ALLOWED_ORIGINS=[], CACHES={"default": {
                           "BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
                       DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
    def test_hammasi_ogohlantiradi(self):
        self.assertTrue({"integrations.W003", "integrations.W004", "integrations.W005", "integrations.W006",
                         "integrations.W007"} <= self.ids())

    @override_settings(TESTING=False, DEBUG=False, INTEGRATION_MODE="real", BACKEND_URL="https://api.example.uz",
                       SITE_URL="https://example.uz", CORS_ALLOWED_ORIGINS=["https://example.uz"],
                       CACHES={"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                                           "LOCATION": "redis://127.0.0.1:6379/1"}},
                       DATABASES={"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "edu"}})
    def test_sozlangan(self):
        self.assertFalse({"integrations.W003", "integrations.W004", "integrations.W005", "integrations.W006",
                          "integrations.W007"} & self.ids())

    def test_oddiy_checkda_yoq(self):
        self.assertFalse({m.id for m in run_checks(tags=["integrations"])} & {"integrations.W003"})
