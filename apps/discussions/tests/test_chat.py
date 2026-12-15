"""Talaba uchun guruh chati (`/api/v1`), servis qoidalari va Django admin sahifalari."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import PASSWORD, CacheClearMixin, client_for, make_candidate, make_mentor
from apps.courses.tests.factories import make_course
from apps.learning.models import Enrollment

from ..models import Message, MessageReport, ReportStatus
from ..services import chat as service

API = "/api/v1"


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        course = make_course()
        self.group = make_group(course, title="A guruh")
        self.other = make_group(course, title="B guruh")
        self.mentor = make_mentor(groups=[self.group])
        self.ali = make_candidate("998901110001", "30101900000001")
        self.vali = make_candidate("998901110002", "30101900000002")
        self.outsider = make_candidate("998901110003", "30101900000003")
        for user in (self.ali, self.vali):
            Enrollment.objects.create(user=user, course=course, group=self.group)
        Enrollment.objects.create(user=self.outsider, course=course, group=self.other)
        self.chat = service.chat_of(self.group)
        self.as_ali, self.as_vali = client_for(self.ali), client_for(self.vali)
        self.url = f"{API}/groups/{self.group.pk}/chat"

    def say(self, client, text, **extra):
        return client.post(f"{self.url}/messages", {"text": text, **extra}, format="json")


class CandidateChatTests(Base):
    def test_yozish_oqish_mentor_belgisi(self):
        res = self.say(self.as_ali, "  Salom, savolim bor  ")
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual((body["text"], body["mine"], body["mentor"]), ("Salom, savolim bor", True, False))
        self.assertIsInstance(body["createdAt"], int)                          # epoch ms
        reply = service.post(self.chat, self.mentor, "Javob", reply_to_id=body["id"])
        service.set_pinned(reply, self.mentor, True)

        items = self.as_vali.get(f"{self.url}/messages").json()["items"]
        self.assertEqual([i["text"] for i in items], ["Salom, savolim bor", "Javob"])
        self.assertEqual((items[0]["mine"], items[1]["mentor"]), (False, True))
        self.assertEqual(items[1]["replyTo"]["text"], "Salom, savolim bor")
        head = self.as_vali.get(self.url).json()
        self.assertEqual((head["canWrite"], head["total"], [p["id"] for p in head["pinned"]]),
                         (True, 2, [str(reply.pk)]))

    def test_begona_guruh_va_xodim(self):
        client = client_for(self.outsider)
        self.assertEqual(client.get(self.url).status_code, 404)
        self.assertEqual(self.say(client, "Salom").status_code, 404)
        self.assertEqual(client.get(f"{API}/groups/notog'ri/chat").status_code, 404)
        message = service.post(self.chat, self.ali, "Salom")
        self.assertEqual(client.delete(f"{API}/chat/messages/{message.pk}").status_code, 404)
        self.assertEqual(client_for(self.mentor).get(self.url).status_code, 404)  # xodim — admin API orqali

    def test_bosh_uzun_va_javob_xatolari(self):
        self.assertEqual(self.say(self.as_ali, "   ").json()["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(self.say(self.as_ali, "x" * 2001).status_code, 400)
        hidden = service.post(self.chat, self.vali, "Yashirin")
        service.set_hidden(hidden, self.mentor, True)
        res = self.say(self.as_ali, "Javob", replyToId=str(hidden.pk))
        self.assertEqual(res.json()["error"]["code"], "NOT_FOUND")

    def test_yopilgan_chat(self):
        service.close(self.chat, self.mentor)
        head = self.as_ali.get(self.url).json()
        self.assertEqual((head["closed"], head["canWrite"]), (True, False))
        res = self.say(self.as_ali, "Salom")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (422, "CHAT_CLOSED"))
        self.assertEqual(self.as_ali.get(f"{self.url}/messages").status_code, 200)   # o'qish mumkin
        service.reopen(self.chat)
        self.assertEqual(self.say(self.as_ali, "Salom").status_code, 201)

    def test_tezlik_cheklovi(self):
        for n in range(10):
            self.assertEqual(self.say(self.as_ali, f"xabar {n}").status_code, 201)
        res = self.say(self.as_ali, "yana")
        self.assertEqual((res.status_code, res.json()["error"]["code"]), (429, "TOO_MANY_REQUESTS"))
        self.assertIn("retryAfter", res.json()["error"]["details"])
        self.assertEqual(self.say(self.as_vali, "men yoza olaman").status_code, 201)
        for n in range(15):                                                     # xodimga cheklov yo'q
            service.post(self.chat, self.mentor, f"e'lon {n}")

    def test_ochirish(self):
        own = service.post(self.chat, self.ali, "Xato yozdim")
        other = service.post(self.chat, self.vali, "Boshqaniki")
        reply = service.post(self.chat, self.vali, "Iqtibos", reply_to_id=own.pk)
        self.assertEqual(self.as_ali.delete(f"{API}/chat/messages/{other.pk}").status_code, 403)
        self.assertEqual(self.as_ali.delete(f"{API}/chat/messages/{own.pk}").status_code, 204)
        items = self.as_vali.get(f"{self.url}/messages").json()["items"]
        self.assertEqual([i["id"] for i in items], [str(other.pk), str(reply.pk)])
        self.assertIsNone(items[1]["replyTo"]["text"])                         # o'chirilgan iqtibos
        self.assertEqual(self.as_ali.delete(f"{API}/chat/messages/{own.pk}").status_code, 404)
        res = self.say(self.as_vali, "Yana", replyToId=str(own.pk))            # o'chirilganga javob yo'q
        self.assertEqual(res.json()["error"]["code"], "NOT_FOUND")

    def test_shikoyat(self):
        message = service.post(self.chat, self.vali, "Reklama")
        url = f"{API}/chat/messages/{message.pk}/report"
        self.assertEqual(self.as_ali.post(url, {"reason": "spam", "comment": "Reklama"}, format="json")
                         .status_code, 201)
        res = self.as_ali.post(url, {"reason": "spam"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "ALREADY_REPORTED")
        res = self.as_vali.post(url, {"reason": "spam"}, format="json")
        self.assertEqual(res.json()["error"]["code"], "NOT_ALLOWED")              # o'z xabariga
        self.assertEqual(self.as_ali.post(url, {"reason": "boshqacha"}, format="json").status_code, 400)
        self.assertEqual(MessageReport.objects.get().status, ReportStatus.OPEN)

    def test_yashirilgan_talabaga_korinmaydi(self):
        message = service.post(self.chat, self.vali, "Haqorat")
        service.set_pinned(message, self.mentor, True)
        service.set_hidden(message, self.mentor, True)
        self.assertEqual(self.as_ali.get(f"{self.url}/messages").json()["items"], [])
        self.assertEqual(self.as_ali.get(self.url).json()["pinned"], [])
        self.assertEqual(self.as_ali.post(f"{API}/chat/messages/{message.pk}/report", {"reason": "abuse"},
                                          format="json").status_code, 404)

    def test_kursor_bilan_varaqlash(self):
        start, ids = timezone.now(), []
        for n in range(5):
            message = service.post(self.chat, self.mentor, f"#{n}")
            Message.objects.filter(pk=message.pk).update(created_at=start + timedelta(seconds=n))
            ids.append(str(message.pk))
        page = self.as_ali.get(f"{self.url}/messages?limit=2").json()
        self.assertEqual(([i["id"] for i in page["items"]], page["hasMore"]), (ids[3:], True))
        page = self.as_ali.get(f"{self.url}/messages?limit=2&before={ids[3]}").json()
        self.assertEqual(([i["id"] for i in page["items"]], page["hasMore"]), (ids[1:3], True))
        page = self.as_ali.get(f"{self.url}/messages?limit=2&before={ids[1]}").json()
        self.assertEqual(([i["id"] for i in page["items"]], page["hasMore"]), (ids[:1], False))
        page = self.as_ali.get(f"{self.url}/messages?after={ids[2]}").json()
        self.assertEqual(([i["id"] for i in page["items"]], page["hasMore"]), (ids[3:], False))
        self.assertEqual(self.as_ali.get(f"{self.url}/messages?before=yoq").status_code, 400)


class ServiceTests(Base):
    def test_javobsiz(self):
        question = service.post(self.chat, self.ali, "Savol")
        service.post(self.chat, self.vali, "Menda ham shu savol", reply_to_id=question.pk)
        answered = service.post(self.chat, self.vali, "Boshqa savol")
        service.post(self.chat, self.mentor, "Javob", reply_to_id=answered.pk)
        service.post(self.chat, self.mentor, "E'lon")
        self.assertEqual(list(service.unanswered(Message.objects.all())), [question])

    def test_yashirish_va_ochirish_shikoyatni_yopadi(self):
        one, two = service.post(self.chat, self.vali, "Bir"), service.post(self.chat, self.vali, "Ikki")
        service.report(one, self.ali, "spam")
        service.report(two, self.ali, "abuse")
        self.assertTrue(service.set_hidden(one, self.mentor, True))
        self.assertFalse(service.set_hidden(one, self.mentor, True))
        service.soft_delete(two, self.mentor)
        self.assertEqual(set(MessageReport.objects.values_list("status", "resolved_by")),
                         {(ReportStatus.ACCEPTED, self.mentor.pk)})
        self.assertEqual((service.close(self.chat), service.close(self.chat)), (True, False))
        self.assertEqual((service.reopen(self.chat), service.reopen(self.chat)), (True, False))


class DjangoAdminTests(Base):
    def test_sahifalar_va_amallar(self):
        message = service.post(self.chat, self.ali, "Salom")
        service.report(message, self.vali, "spam")
        admin = User.objects.create_superuser(phone="998930000088", password=PASSWORD)
        self.client.force_login(admin)
        for url in ("/admin/discussions/groupchat/", f"/admin/discussions/groupchat/{self.chat.pk}/change/",
                    "/admin/discussions/message/", f"/admin/discussions/message/{message.pk}/change/",
                    "/admin/discussions/messagereport/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.post("/admin/discussions/message/", {"action": "hide_messages",
                                                          "_selected_action": [str(message.pk)]})
        self.client.post("/admin/discussions/groupchat/", {"action": "close_chats",
                                                            "_selected_action": [str(self.chat.pk)]})
        message.refresh_from_db()
        self.chat.refresh_from_db()
        self.assertEqual((message.hidden_by, self.chat.closed_by), (admin, admin))
        self.assertEqual(MessageReport.objects.get().status, ReportStatus.ACCEPTED)
