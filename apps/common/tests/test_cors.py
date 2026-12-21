"""CORS: frontend `withCredentials` bilan so'rasa ham javobda aniq origin + credentials (serverda — faqat ruxsat etilganlar)."""
from django.test import TestCase, override_settings


@override_settings(CORS_ALLOWED_ORIGINS=["https://front.example.uz"])
class CorsTests(TestCase):
    def preflight(self, origin):
        return self.client.options("/api/admin/v1/auth/login", HTTP_ORIGIN=origin,
                                   HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                                   HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type")

    def test_ruxsat_etilgan_frontend(self):
        res = self.preflight("https://front.example.uz")
        self.assertEqual(res.headers.get("access-control-allow-origin"), "https://front.example.uz")
        self.assertEqual(res.headers.get("access-control-allow-credentials"), "true")

    def test_begona_manzil_yopiq(self):
        self.assertNotIn("access-control-allow-origin", self.preflight("http://localhost:5173").headers)
