"""Admin API: muhokamalar (guruh chati) — ruxsatlar (rol / mentor / begona), moderatsiya, shikoyatlar."""
from apps.common.tests.helpers import client_for, make_candidate, make_staff
from apps.discussions.models import Message, MessageReport, ReportStatus
from apps.discussions.services import chat as service
from apps.learning.models import Enrollment
from apps.staff.models import AuditLog

from .test_api import Base
from .test_auth import API, admin_client


class DiscussionBase(Base):
    def setUp(self):
        super().setUp()
        self.vali = make_candidate("998901112266", "30101900000044")
        Enrollment.objects.create(user=self.vali, course=self.course, group=self.group)
        self.chat = service.chat_of(self.group)
        self.question = service.post(self.chat, self.candidate, "Savol: rubrika qayerda?")
        self.url = f"{API}/discussions/{self.group.pk}"


class AccessTests(DiscussionBase):
    def test_mentor_faqat_oz_guruhi(self):
        service.post(service.chat_of(self.other), self.stranger, "B guruhdagi e'lon")
        items = self.as_mentor.get(f"{API}/discussions").json()["items"]
        self.assertEqual([(i["group"]["title"], i["messages"], i["unanswered"]) for i in items], [("A guruh", 1, 1)])
        self.assertEqual(self.as_mentor.get(f"{API}/discussions/{self.other.pk}").status_code, 404)
        stranger = admin_client(self.stranger)
        self.assertEqual(stranger.get(f"{self.url}/messages").status_code, 404)
        self.assertEqual(stranger.post(f"{API}/discussions/messages/{self.question.pk}/hide").status_code, 404)
        self.assertEqual(self.as_super.get(f"{API}/discussions").json()["total"], 2)

    def test_rolsiz_va_moderator(self):
        nobody = admin_client(make_staff(phone="998935550003", role=None))
        self.assertEqual(nobody.get(f"{API}/discussions").status_code, 403)
        moderator = admin_client(make_staff(phone="998935550004", role="Moderator"))
        self.assertEqual(moderator.get(f"{API}/discussions").json()["total"], 2)       # rol — hamma guruh
        self.assertEqual(moderator.post(f"{self.url}/messages", {"text": "Salom"}, format="json").status_code,
                         403)                                                            # create yo'q
        self.assertEqual(moderator.post(f"{API}/discussions/messages/{self.question.pk}/pin").status_code, 200)

    def test_ochirish_faqat_rol_bilan(self):
        url = f"{API}/discussions/messages/{self.question.pk}"
        self.assertEqual(self.as_mentor.delete(url).status_code, 403)                  # mentorda delete yo'q
        self.assertEqual(self.as_super.delete(url).status_code, 204)
        self.question.refresh_from_db()
        self.assertEqual(self.question.deleted_by, self.super)
        self.assertEqual(self.as_super.delete(url).status_code, 404)
        self.assertTrue(AuditLog.objects.filter(action="discussion.delete").exists())


class MentorWorkTests(DiscussionBase):
    def test_javob_yozish_va_javobsiz_filtr(self):
        other = service.post(self.chat, self.vali, "Yana bir savol")
        res = self.as_mentor.post(f"{self.url}/messages", {"text": "Javob", "replyToId": str(self.question.pk)},
                                  format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual((res.json()["mentor"], res.json()["replyTo"]["id"]), (True, str(self.question.pk)))
        body = self.as_mentor.get(f"{self.url}/messages?filter=unanswered").json()
        self.assertEqual([i["id"] for i in body["items"]], [str(other.pk)])
        items = {i["id"]: i for i in self.as_mentor.get(f"{self.url}/messages").json()["items"]}
        self.assertEqual((items[str(self.question.pk)]["answered"], items[str(other.pk)]["answered"]), (True, False))
        self.assertEqual(items[str(other.pk)]["authorPhone"], self.vali.phone)
        # talaba ko'rinishida xodim xabari "Mentor" belgisi bilan
        candidate_items = client_for(self.candidate).get(f"/api/v1/groups/{self.group.pk}/chat/messages").json()
        self.assertTrue(candidate_items["items"][-1]["mentor"])

    def test_mahkamlash_yashirish(self):
        pin = f"{API}/discussions/messages/{self.question.pk}/pin"
        hide = f"{API}/discussions/messages/{self.question.pk}/hide"
        self.assertTrue(self.as_mentor.post(pin).json()["pinned"])
        self.assertEqual([m["id"] for m in self.as_mentor.get(self.url).json()["pinned"]], [str(self.question.pk)])
        body = self.as_mentor.post(hide).json()
        self.assertEqual((body["hidden"], body["hiddenBy"]["id"]), (True, str(self.mentor.pk)))
        hidden = self.as_mentor.get(f"{self.url}/messages?filter=hidden").json()["items"]
        self.assertEqual([i["id"] for i in hidden], [str(self.question.pk)])              # xodim ko'radi
        self.assertEqual(self.as_mentor.get(f"{API}/discussions").json()["items"][0]["unanswered"], 0)
        self.assertFalse(self.as_mentor.delete(hide).json()["hidden"])
        self.assertFalse(self.as_mentor.delete(pin).json()["pinned"])
        self.assertEqual(AuditLog.objects.filter(action__startswith="discussion.").count(), 4)
        self.as_mentor.delete(pin)                                                       # o'zgarmasa jurnal yo'q
        self.assertEqual(AuditLog.objects.filter(action__startswith="discussion.").count(), 4)

    def test_yopish_va_ochish(self):
        body = self.as_mentor.post(f"{self.url}/close").json()
        self.assertEqual((body["closed"], body["closedBy"]["id"]), (True, str(self.mentor.pk)))
        res = self.as_mentor.post(f"{self.url}/messages", {"text": "Salom"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "CHAT_CLOSED")
        self.assertEqual(self.as_mentor.get(f"{API}/discussions?state=closed").json()["total"], 1)
        self.assertEqual(self.as_mentor.get(f"{API}/discussions?state=open").json()["total"], 0)
        self.assertFalse(self.as_mentor.delete(f"{self.url}/close").json()["closed"])

    def test_varaqlash_va_xato_kursor(self):
        body = self.as_mentor.get(f"{self.url}/messages?limit=1").json()
        self.assertEqual((len(body["items"]), body["hasMore"]), (1, False))
        self.assertEqual(self.as_mentor.get(f"{self.url}/messages?before=yoq").status_code, 404)


class ReportTests(DiscussionBase):
    def setUp(self):
        super().setUp()
        self.report = service.report(self.question, self.vali, "spam", "Reklama")

    def test_royxat_va_rad_etish(self):
        body = self.as_mentor.get(f"{API}/discussions/reports").json()
        self.assertEqual(body["total"], 1)
        item = body["items"][0]
        self.assertEqual((item["reason"], item["group"]["title"], item["message"]["text"]),
                         ("spam", "A guruh", self.question.text))
        self.assertEqual(admin_client(self.stranger).get(f"{API}/discussions/reports").json()["total"], 0)
        reported = self.as_mentor.get(f"{self.url}/messages?filter=reported").json()["items"]
        self.assertEqual(len(reported[0]["reports"]), 1)
        url = f"{API}/discussions/reports/{self.report.pk}/reject"
        self.assertEqual(admin_client(self.stranger).post(url).status_code, 404)
        self.assertEqual(self.as_mentor.post(url).json()["status"], "rejected")
        self.assertEqual(self.as_mentor.post(url).json()["error"]["code"], "NOT_ALLOWED")
        self.assertEqual(self.as_mentor.get(f"{API}/discussions/reports").json()["total"], 0)
        self.assertEqual(self.as_mentor.get(f"{API}/discussions/reports?status=all").json()["total"], 1)

    def test_yashirish_shikoyatni_qabul_qiladi_va_bosh_sahifa(self):
        dashboard = self.as_mentor.get(f"{API}/dashboard").json()["discussions"]
        self.assertEqual(dashboard, {"unanswered": 1, "openReports": 1})
        self.as_mentor.post(f"{API}/discussions/messages/{self.question.pk}/hide")
        self.assertEqual(MessageReport.objects.get().status, ReportStatus.ACCEPTED)
        self.assertEqual(self.as_mentor.get(f"{API}/dashboard").json()["discussions"],
                         {"unanswered": 0, "openReports": 0})
        self.assertEqual(Message.objects.count(), 1)
