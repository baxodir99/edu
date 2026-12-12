from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings

from apps.integrations import iiv
from apps.integrations.base import IntegrationUnavailable

PAYLOAD = {
    "status": 1,
    "data": {
        "ps_ser": "ab", "ps_num": "34567", "pnfl": "30101900000017",
        "sname": "SINOVOV", "fname": "SINOV", "mname": "SINOVOVICH",
        "birth_date": "1990-01-01", "sex": "1", "birth_place": "TOSHKENT",
        "doc_give_place": "IIB", "matches_date_end_document": "2030-01-01",
        "photo": "base64...",
    },
}


def response(status=200, body=None):
    res = mock.Mock(status_code=status)
    res.json.return_value = body if body is not None else PAYLOAD
    return res


@override_settings(INTEGRATION_MODE="real")
class RealIivTests(SimpleTestCase):
    @mock.patch("apps.integrations.iiv.requests.get")
    def test_topildi(self, get):
        get.return_value = response()
        citizen = iiv.lookup("30101900000017", "AB0034567")
        self.assertEqual(citizen.full_name, "SINOVOV SINOV SINOVOVICH")
        self.assertEqual(citizen.passport_series, "AB")
        self.assertEqual(citizen.passport_number, "0034567")  # oldidagi nollar tiklanadi
        self.assertEqual(str(citizen.birth_date), "1990-01-01")
        _, kwargs = get.call_args
        self.assertEqual(kwargs["params"], {"imie": "30101900000017", "ps": "AB0034567"})

    @mock.patch("apps.integrations.iiv.requests.get")
    def test_status_0_topilmadi(self, get):
        get.return_value = response(body={"status": 0, "data": None})
        with self.assertRaises(iiv.CitizenNotFound):
            iiv.lookup("30101900000017", "AB0034567")

    @mock.patch("apps.integrations.iiv.requests.get")
    def test_boshqa_jshshir_qaytsa_topilmadi(self, get):
        get.return_value = response()
        with self.assertRaises(iiv.CitizenNotFound):
            iiv.lookup("30101900000099", "AB0034567")

    @mock.patch("apps.integrations.iiv.requests.get")
    def test_5xx_va_tarmoq_xatosi_unavailable(self, get):
        get.return_value = response(status=502)
        with self.assertRaises(IntegrationUnavailable):
            iiv.lookup("30101900000017", "AB0034567")
        get.side_effect = requests.ConnectionError("x")
        with self.assertRaises(IntegrationUnavailable):
            iiv.lookup("30101900000017", "AB0034567")


class MockIivTests(SimpleTestCase):
    def test_mock_qoidalari(self):
        self.assertTrue(iiv.lookup("30101900000017", "AB1234567").full_name)
        with self.assertRaises(iiv.CitizenNotFound):
            iiv.lookup("30101900000017", "XX1234567")
        with self.assertRaises(IntegrationUnavailable):
            iiv.lookup("30101900000017", "ZZ1234567")
