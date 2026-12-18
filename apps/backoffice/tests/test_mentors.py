"""Mentorlar: ochiq ro'yxat (bosh sahifa, `/api/v1/mentors`) va admin CRUD (`/api/admin/v1/mentors`)."""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.common.tests.helpers import CacheClearMixin, make_mentor, make_staff
from apps.courses.models import Mentor
from apps.courses.tests.factories import make_course
from apps.staff.models import AuditLog

from .test_auth import API, admin_client
from .test_content import png

PUBLIC = "/api/v1/mentors"


class PublicMentorTests(TestCase):
    def test_faqat_belgilanganlar_tartib_bilan(self):
        Mentor.objects.create(name="Yashirin Mentor", position="x")
        Mentor.objects.create(name="Ikkinchi Mentor", position="Dotsent", show_on_landing=True, order=2)
        first = Mentor.objects.create(name="Birinchi Mentor", position="Professor, PhD", bio="To'qima.",
                                      show_on_landing=True, order=1)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer eskirgan")              # ochiq — token tekshirilmaydi
        res = client.get(PUBLIC)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()[0], {"id": str(first.pk), "name": "Birinchi Mentor", "role": "Professor, PhD",
                                         "bio": "To'qima.", "photo": None})
        self.assertEqual([row["name"] for row in res.json()], ["Birinchi Mentor", "Ikkinchi Mentor"])


class AdminMentorTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.editor = admin_client(make_staff(phone="998935550030", role="Kontent menejeri"))

    def upload(self):
        res = self.editor.post(f"{API}/uploads", {"file": png(), "kind": "image"}, format="multipart")
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()["id"]

    def test_qoshish_tahrirlash_ochirish(self):
        self.assertEqual(self.editor.post(f"{API}/mentors", {"position": "x"}, format="json").status_code, 400)
        res = self.editor.post(f"{API}/mentors", {
            "name": "Sinov Mentorov", "position": "Katta o'qituvchi", "bio": "To'qima.",
            "photoMediaId": self.upload(), "showOnLanding": True, "order": 3}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["showOnLanding"], body["order"], body["courses"]), (True, 3, 0))
        self.assertTrue(body["photo"].startswith("http://testserver/media/"))
        public = APIClient().get(PUBLIC).json()
        self.assertEqual((public[0]["name"], public[0]["photo"]), ("Sinov Mentorov", body["photo"]))

        url = f"{API}/mentors/{body['id']}"
        res = self.editor.patch(url, {"showOnLanding": False, "photoMediaId": None}, format="json")
        self.assertEqual((res.json()["showOnLanding"], res.json()["photo"], res.json()["name"]),
                         (False, None, "Sinov Mentorov"))
        self.assertEqual(APIClient().get(PUBLIC).json(), [])
        self.assertEqual(self.editor.get(url).json()["bio"], "To'qima.")
        self.assertEqual(self.editor.patch(url, {"photoMediaId": "00000000-0000-0000-0000-000000000000"},
                                           format="json").status_code, 400)

        course = make_course()                                                # o'z mentori bilan
        course.mentor_id = body["id"]
        course.save()
        res = self.editor.delete(url)
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (409, "CONTENT_IN_USE"))
        items = self.editor.get(f"{API}/mentors").json()["items"]
        self.assertEqual({row["name"]: row["courses"] for row in items}["Sinov Mentorov"], 1)
        course.delete()
        self.assertEqual(self.editor.delete(url).status_code, 204)
        self.assertEqual(self.editor.get(url).status_code, 404)
        self.assertEqual(set(AuditLog.objects.filter(action__startswith="mentor.").values_list("action", flat=True)),
                         {"mentor.create", "mentor.update", "mentor.delete"})

    def test_akkaunt_va_ruxsat(self):
        staff = make_staff(phone="998935550031", role=None)
        first = self.editor.post(f"{API}/mentors", {"name": "A", "userId": str(staff.pk)}, format="json")
        self.assertEqual((first.status_code, first.json()["userId"]), (201, str(staff.pk)))
        second = self.editor.post(f"{API}/mentors", {"name": "B", "userId": str(staff.pk)}, format="json")
        self.assertEqual(second.json()["error"]["details"]["fields"], {"userId": ["Bu xodim boshqa mentorga "
                                                                                 "biriktirilgan."]})
        res = self.editor.post(f"{API}/mentors", {"name": "C", "userId": "00000000-0000-0000-0000-000000000000"},
                               format="json")
        self.assertEqual(res.status_code, 400)
        res = self.editor.patch(f"{API}/mentors/{first.json()['id']}", {"userId": None}, format="json")
        self.assertIsNone(res.json()["userId"])
        moderator = admin_client(make_staff(phone="998935550032", role="Moderator"))
        self.assertEqual(moderator.post(f"{API}/mentors", {"name": "D"}, format="json").status_code, 403)
        mentor = admin_client(make_mentor(phone="998935550033"))
        self.assertEqual(mentor.get(f"{API}/mentors").status_code, 403)
