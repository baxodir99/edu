import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.common.tests.helpers import PASSWORD, CacheClearMixin, client_for, make_candidate
from apps.courses.models import CourseAccess
from apps.courses.tests.factories import make_course
from apps.learning.models import Enrollment

from ..models import Application, ApplicationStatus
from .factories import make_group

PDF = b"%PDF-1.4 sinov"


def pdf(name="hujjat.pdf", content=PDF):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class GroupsTests(TestCase):
    def setUp(self):
        self.course = make_course()
        self.group = make_group(self.course)

    def url(self, course_id=None):
        return f"/api/v1/courses/{course_id or self.course.id}/groups"

    def test_guruhlar(self):
        make_group(self.course, title="Yashirin", is_published=False)
        body = APIClient().get(self.url()).json()
        self.assertEqual([g["title"] for g in body], ["Sinov guruhi"])
        group = body[0]
        self.assertEqual((group["seatsLeft"], group["price"], group["admissionOpen"]), (200, 1_500_000, True))
        self.assertEqual(group["courseId"], str(self.course.id))

    def test_qabul_yopiq_yoki_joy_tolgan(self):
        now = timezone.now()
        make_group(self.course, title="Yopiq", admission_closes_at=now - timedelta(hours=1),
                   admission_opens_at=now - timedelta(days=5))
        full = make_group(self.course, title="To'la", capacity=1)
        candidate = make_candidate()
        Application.objects.create(candidate=candidate, group=full, status=ApplicationStatus.APPROVED,
                                   paid_at=now)
        body = {g["title"]: g for g in APIClient().get(self.url()).json()}
        self.assertFalse(body["Yopiq"]["admissionOpen"])
        self.assertEqual((body["To'la"]["seatsLeft"], body["To'la"]["admissionOpen"]), (0, False))

    def test_notogri_kurs(self):
        self.assertEqual(APIClient().get(self.url("abc")).status_code, 404)
        self.assertEqual(APIClient().get(self.url("00000000-0000-0000-0000-000000000000")).json(), [])


class ProfileTests(TestCase):
    def test_profil(self):
        body = client_for(make_candidate()).get("/api/v1/applicant/profile").json()
        self.assertEqual(body, {"pinfl": "30101900000017", "passport": "AB 1234567",
                                "fullName": "SINOVOV SINOV", "documents": []})

    def test_tokensiz(self):
        self.assertEqual(APIClient().get("/api/v1/applicant/profile").status_code, 401)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ApplicationTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.course = make_course()
        self.group = make_group(self.course)
        self.user = make_candidate()
        self.client = client_for(self.user)

    def submit(self, group=None, **extra):
        return self.client.post("/api/v1/applications", {"groupId": str((group or self.group).id), **extra},
                                format="multipart")

    def test_sertifikat_fayli_tekshiriladi(self):
        res = self.submit(languageCertificate=pdf("virus.exe"))
        self.assertEqual((res.status_code, list(res.json()["error"]["details"]["fields"])), (400, ["languageCertificate"]))
        with self.settings(UPLOAD_MAX_MB=0):
            self.assertEqual(self.submit(languageCertificate=pdf()).status_code, 400)

    def test_topshirish_va_royxat(self):
        res = self.submit(languageCertificate=pdf("ielts.pdf"))
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual((body["status"], body["course"], body["paid"]), ("pending", self.course.title, False))
        self.assertTrue(body["languageCertificate"].startswith("ielts"))
        listed = self.client.get("/api/v1/applications").json()
        self.assertEqual([a["id"] for a in listed], [body["id"]])
        self.assertEqual(listed[0]["note"], "Hujjatlaringiz ko'rib chiqilmoqda.")

    def test_json_bilan_ham(self):
        res = self.client.post("/api/v1/applications", {"groupId": str(self.group.id)}, format="json")
        self.assertEqual(res.status_code, 201)

    def test_bitta_kursga_bitta_faol_ariza(self):
        self.submit()
        other = make_group(self.course, title="Boshqa oqim")
        for group in (self.group, other):
            res = self.submit(group)
            self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "ALREADY_APPLIED"))

    def test_rad_etilgandan_keyin_qayta(self):
        first = Application.objects.get(pk=self.submit().json()["id"])
        first.status, first.reject_reason = ApplicationStatus.REJECTED, "Sertifikat yo'q"
        first.save()
        self.assertEqual(self.submit().status_code, 201)
        notes = [a["note"] for a in self.client.get("/api/v1/applications").json()]
        self.assertIn("Sertifikat yo'q", notes)

    def test_qabul_yopiq_joy_yoq_guruh_yoq(self):
        now = timezone.now()
        closed = make_group(self.course, title="Yopiq", admission_opens_at=now + timedelta(days=1),
                            admission_closes_at=now + timedelta(days=5))
        self.assertEqual(self.submit(closed).json()["error"]["code"], "ADMISSION_CLOSED")
        full = make_group(self.course, title="To'la", capacity=1)
        Application.objects.create(candidate=make_candidate(phone="998901110000", pinfl="30101900000025"),
                                   group=full, status=ApplicationStatus.APPROVED, paid_at=now)
        self.assertEqual(self.submit(full).json()["error"]["code"], "GROUP_FULL")
        hidden = make_group(self.course, title="Yashirin", is_published=False)
        self.assertEqual(self.submit(hidden).status_code, 404)
        res = self.client.post("/api/v1/applications", {"groupId": "abc"}, format="json")
        self.assertEqual((res.status_code, list(res.json()["error"]["details"]["fields"])), (400, ["groupId"]))

    def test_kursda_oqiyotgan(self):
        Enrollment.objects.create(user=self.user, course=self.course, group=make_group(self.course, title="Eski"))
        self.assertEqual(self.submit().json()["error"]["code"], "ALREADY_ENROLLED")

    def test_izohlar(self):
        from ..services.applications import note_for
        app = Application(group=self.group, status=ApplicationStatus.APPROVED)
        self.assertIn("invoice", note_for(app))
        app.paid_at = timezone.now()
        self.assertIn("boshlanadi", note_for(app))


class EnrollTests(TestCase):
    def setUp(self):
        self.user = make_candidate()
        self.client = client_for(self.user)

    def test_tekin_kursga_yozilish(self):
        course = make_course(access=CourseAccess.OPEN)
        url = f"/api/v1/courses/{course.id}/enroll"
        res = self.client.post(url)
        self.assertEqual((res.status_code, res.json()["status"]), (201, "active"))
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(Enrollment.objects.count(), 1)

    def test_pullik_va_notogri(self):
        paid = make_course()
        res = self.client.post(f"/api/v1/courses/{paid.id}/enroll")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "COURSE_REQUIRES_APPLICATION"))
        self.assertEqual(self.client.post("/api/v1/courses/abc/enroll").status_code, 404)
        self.assertEqual(APIClient().post(f"/api/v1/courses/{paid.id}/enroll").status_code, 401)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(phone="998930000001", password=PASSWORD)
        self.client.force_login(self.admin)
        self.group = make_group(make_course(), capacity=2)
        self.user = make_candidate()
        self.application = Application.objects.create(candidate=self.user, group=self.group)

    def change(self, **data):
        url = f"/admin/admissions/application/{self.application.pk}/change/"
        existing = self.application.invoices.count()
        management = {"invoices-TOTAL_FORMS": existing, "invoices-INITIAL_FORMS": existing,
                      "invoices-MIN_NUM_FORMS": 0, "invoices-MAX_NUM_FORMS": 1000}
        for index, invoice in enumerate(self.application.invoices.order_by("-created_at")):
            management[f"invoices-{index}-id"] = invoice.pk
            management[f"invoices-{index}-application"] = self.application.pk
        return self.client.post(url, {"decision": "", "reject_reason": "", **management, **data})

    def test_sahifalar(self):
        for url in ("/admin/admissions/coursegroup/", "/admin/admissions/coursegroup/add/",
                    f"/admin/admissions/coursegroup/{self.group.pk}/change/",
                    "/admin/admissions/application/", f"/admin/admissions/application/{self.application.pk}/change/",
                    "/admin/learning/enrollment/",
                    "/admin/learning/enrollment/add/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_tasdiqlash(self):
        self.assertEqual(self.change(decision="approve").status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual((self.application.status, self.application.reviewed_by), ("approved", self.admin))
        self.assertEqual(self.change(decision="approve").status_code, 200)   # ikkinchi marta — xato

    def test_rad_etish_sababsiz_bolmaydi(self):
        self.assertEqual(self.change(decision="reject").status_code, 200)
        self.assertEqual(self.change(decision="reject", reject_reason="Diplom mos emas").status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual((self.application.status, self.application.reject_reason), ("rejected", "Diplom mos emas"))

    def test_qarorsiz_saqlash_hech_narsani_ozgartirmaydi(self):
        self.change(reject_reason="tasodifiy matn")
        self.application.refresh_from_db()
        self.assertEqual((self.application.status, self.application.reject_reason), ("pending", ""))

    def test_tolanganni_rad_etib_bolmaydi(self):
        self.application.status, self.application.paid_at = "approved", timezone.now()
        self.application.save()
        self.assertEqual(self.change(decision="reject", reject_reason="x").status_code, 200)

    def test_ommaviy_tasdiqlash(self):
        other = Application.objects.create(candidate=make_candidate(phone="998901110000", pinfl="30101900000025"),
                                           group=self.group, status=ApplicationStatus.REJECTED)
        res = self.client.post("/admin/admissions/application/", {
            "action": "approve_selected", "_selected_action": [self.application.pk, other.pk]}, follow=True)
        self.assertContains(res, "Tasdiqlandi: 1.")
        other.refresh_from_db()
        self.assertEqual(other.status, "rejected")

    def test_guruh_faqat_pullik_kursga(self):
        from django.core.exceptions import ValidationError
        group = make_group(make_course(title="Tekin", access=CourseAccess.OPEN))
        with self.assertRaises(ValidationError):
            group.full_clean()


class PrivateFileTests(TestCase):
    def setUp(self):
        self.user = make_candidate()
        group = make_group(make_course())
        client_for(self.user).post("/api/v1/applications", {"groupId": str(group.id), "languageCertificate": pdf()},
                                   format="multipart")
        self.application = Application.objects.get()

    def test_fayl_ochiq_media_da_emas(self):
        from django.conf import settings
        path = self.application.language_certificate.path
        self.assertTrue(path.startswith(str(settings.PRIVATE_MEDIA_ROOT)))
        self.assertFalse(path.startswith(str(settings.MEDIA_ROOT)))

    def test_faqat_xodimga(self):
        url = f"/admin/files/certificate/{self.application.pk}"
        self.assertEqual(self.client.get(url).status_code, 302)        # login sahifasiga
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 302)        # nomzod — xodim emas
        self.client.force_login(User.objects.create_superuser(phone="998930000001", password=PASSWORD))
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(b"".join(res.streaming_content), PDF)
        self.assertEqual(self.client.get(f"/admin/files/document/{self.application.pk}").status_code, 404)
