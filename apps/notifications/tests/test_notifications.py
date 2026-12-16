"""10c: bildirishnomalar (sayt + SMS/email), jonli dars eslatmasi, `/me/notifications`, `/me/stats`."""
import io
from datetime import date, timedelta
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.admissions.tests.factories import make_group
from apps.certificates.services import issuing
from apps.common.tests.helpers import CacheClearMixin, client_for, make_candidate, make_staff
from apps.courses.models import Lesson, LessonType
from apps.courses.tests.factories import make_course
from apps.integrations.base import IntegrationError
from apps.learning.models import ActivityDay, Enrollment, EnrollmentStatus, LessonProgress, LiveSession, TaskSubmission
from apps.learning.services import assessments
from apps.siteconfig.services import config as siteconfig

from ..models import Delivery, Kind, Notification
from ..services import notify


class Base(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.course = make_course()
        self.live = Lesson.objects.create(module=self.course.modules.first(), type=LessonType.ZOOM, title="Jonli",
                                          order=9, duration_min=90)
        self.group = make_group(self.course, starts_on=date.today())
        self.user = make_candidate(email="talaba@example.uz")
        self.enrollment = Enrollment.objects.create(user=self.user, course=self.course, group=self.group)
        self.admin = make_staff()


class EventTests(Base):
    def test_topshiriq_tekshirildi_sayt_va_email(self):
        lesson = Lesson.objects.get(module__course=self.course, type=LessonType.TASK)
        submission = TaskSubmission.objects.create(enrollment=self.enrollment, lesson=lesson,
                                                   submitted_at=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            assessments.review_task(submission, self.admin, accept=False, comment="Izohni kengaytiring")
        note = Notification.objects.get(user=self.user)
        self.assertEqual((note.kind, note.title, note.email, note.sms), (Kind.TASK_REVIEWED, "Topshiriq qaytarildi",
                                                                         Delivery.SENT, ""))
        self.assertIn("Izohni kengaytiring", note.body)
        self.assertEqual(note.data["lesson_id"], str(lesson.pk))
        self.assertEqual((len(mail.outbox), mail.outbox[0].to), (1, ["talaba@example.uz"]))

    def test_sertifikat_sms_va_email_xatolar_va_ochirilgan_kanal(self):
        with mock.patch("apps.integrations.sms.send", side_effect=IntegrationError("x")) as send:
            with self.captureOnCommitCallbacks(execute=True):           # on_commit mock ichida bajarilsin
                certificate, _ = issuing.issue(self.enrollment, self.admin)
        note = Notification.objects.get(kind=Kind.CERTIFICATE_ISSUED)
        self.assertEqual((note.sms, note.email), (Delivery.FAILED, Delivery.SENT))   # xato bildirishnomani buzmaydi
        self.assertIn(certificate.display_number, send.call_args.args[1])
        self.assertEqual(note.data["certificate_id"], str(certificate.pk))
        with override_settings(NOTIFY_SMS=False, NOTIFY_EMAIL=False), self.captureOnCommitCallbacks(execute=True):
            other = notify.certificate_issued(certificate)
        other.refresh_from_db()
        self.assertEqual((other.sms, other.email), (Delivery.SKIPPED, Delivery.SKIPPED))
        self.user.email = ""
        self.user.save()
        with self.captureOnCommitCallbacks(execute=True):
            third = notify.certificate_issued(certificate)
        third.refresh_from_db()
        self.assertEqual((third.sms, third.email), (Delivery.SENT, Delivery.SKIPPED))     # SMS mock rejimda


class LiveReminderTests(Base):
    def session(self, minutes=30, **extra):
        session = LiveSession.objects.get(group=self.group, lesson=self.live)
        session.starts_at = timezone.now() + timedelta(minutes=minutes)
        for name, value in extra.items():
            setattr(session, name, value)
        session.save()
        return session

    def remind(self):
        with self.captureOnCommitCallbacks(execute=True):
            return notify.live_reminders()

    def test_eslatma_bir_marta_va_vaqt_kochsa_qayta(self):
        session = self.session(join_url="https://zoom.us/j/1")
        other = Enrollment.objects.create(user=make_candidate(phone="998907770012", pinfl="31234567890124"),
                                          course=self.course, group=self.group, status=EnrollmentStatus.SUSPENDED)
        with mock.patch("apps.integrations.sms.send") as send:
            self.assertEqual(self.remind(), 1)                       # faqat faol o'qish
            self.assertEqual(self.remind(), 0)                       # bir marta
        self.assertIn("https://zoom.us/j/1", send.call_args.args[1])
        note = Notification.objects.get(user=self.user)
        self.assertEqual((note.kind, note.sms), (Kind.LIVE_REMINDER, Delivery.SENT))
        self.assertFalse(Notification.objects.filter(user=other.user).exists())
        session.refresh_from_db()
        self.assertIsNotNone(session.reminded_at)
        session.starts_at += timedelta(minutes=10)                 # ko'chirildi
        session.save()
        self.assertIsNone(LiveSession.objects.get(pk=session.pk).reminded_at)
        self.assertEqual(self.remind(), 1)

    def test_vaqt_havola_va_sozlama(self):
        self.session(minutes=90)
        self.assertEqual(self.remind(), 0)                           # hali erta (60 daqiqa)
        session = self.session(minutes=30, join_url="https://zoom.us/j/2")
        siteconfig.save({"live_link_before_min": 10})                # havola saytda hali yopiq
        self.assertEqual(self.remind(), 1)
        self.assertNotIn("zoom.us", Notification.objects.get().body)
        session.starts_at += timedelta(minutes=5)
        session.held_at = timezone.now()
        session.save()
        self.assertEqual(self.remind(), 0)                           # o'tkazilgan
        siteconfig.save({"live_reminder_min": 0})
        self.assertEqual(self.remind(), 0)

    def test_buyruq(self):
        self.session()
        out = io.StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command("send_live_reminders", stdout=out)
        self.assertIn("Eslatmalar: 1", out.getvalue())


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.user)
        self.notes = [Notification.objects.create(user=self.user, kind=Kind.TASK_REVIEWED, title=f"N{n}", body="x")
                      for n in range(3)]
        Notification.objects.create(user=self.admin, kind=Kind.TASK_REVIEWED, title="boshqa", body="x")

    def test_royxat_va_oqildi(self):
        body = self.client.get("/api/v1/me/notifications?limit=2").json()
        self.assertEqual((body["unread"], body["total"], len(body["items"])), (3, 3, 2))
        self.assertEqual(set(body["items"][0]), {"id", "kind", "title", "body", "data", "read", "readAt", "createdAt"})
        res = self.client.patch("/api/v1/me/notifications", {"ids": [str(self.notes[0].pk)]}, format="json")
        self.assertEqual(res.json(), {"unread": 2})
        self.assertEqual(self.client.get("/api/v1/me/notifications?unread=true").json()["total"], 2)
        self.assertEqual(self.client.patch("/api/v1/me/notifications", {}, format="json").status_code, 400)
        foreign = Notification.objects.get(user=self.admin)
        self.client.patch("/api/v1/me/notifications", {"ids": [str(foreign.pk)]}, format="json")
        self.assertIsNone(Notification.objects.get(pk=foreign.pk).read_at)       # boshqaniki o'zgarmaydi
        self.assertEqual(self.client.patch("/api/v1/me/notifications", {"all": True}, format="json").json(),
                         {"unread": 0})
        self.assertEqual(self.client.get("/api/v1/me/notifications?page=x").json()["page"], 1)
        from rest_framework.test import APIClient
        self.assertEqual(APIClient().get("/api/v1/me/notifications").status_code, 401)

    def test_statistika(self):
        empty = self.client.get("/api/v1/me/stats").json()
        self.assertEqual(empty, {"coursesCompleted": 0, "hoursLearned": 0.0, "streakDays": 0, "activeToday": False})
        now, today = timezone.now(), timezone.localdate()
        for lesson in Lesson.objects.filter(module__course=self.course, type__in=["zoom_video", "task"]):
            LessonProgress.objects.create(enrollment=self.enrollment, lesson=lesson, completed_at=now)   # 10 + 20 daq
        Enrollment.objects.filter(pk=self.enrollment.pk).update(status=EnrollmentStatus.COMPLETED)
        for back in (1, 2, 3, 5):                                    # kecha, 2, 3 kun oldin; 4-kun uzilgan
            ActivityDay.objects.create(enrollment=self.enrollment, day=today - timedelta(days=back))
        stats = self.client.get("/api/v1/me/stats").json()
        self.assertEqual(stats, {"coursesCompleted": 1, "hoursLearned": 0.5, "streakDays": 3, "activeToday": False})
        ActivityDay.objects.create(enrollment=self.enrollment, day=today)
        self.assertEqual(self.client.get("/api/v1/me/stats").json()["streakDays"], 4)
