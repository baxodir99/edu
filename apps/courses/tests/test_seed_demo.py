import io
import tempfile
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Kind, User

from ..management.commands import seed_demo
from ..models import Course, ExamOption, ExamQuestion, Lesson, LessonPdf, Slide


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
@mock.patch.object(seed_demo, "make_audio", lambda **kw: seed_demo.ContentFile(b"RIFF"))
class SeedDemoTests(TestCase):
    def test_debug_false_da_yozmaydi(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo")
        self.assertFalse(Course.objects.exists())

    def test_toldiradi_va_api_da_korinadi(self):
        call_command("seed_demo", force=True, stdout=io.StringIO())
        self.assertEqual(Course.objects.count(), 3)
        # mentorlar — rolsiz xodimlar, guruhlarga biriktirilgan (mentorlik rol emas)
        self.assertEqual(User.objects.filter(kind=Kind.STAFF, role=None, mentor_profile__isnull=False).count(), 3)
        self.assertEqual(set(Lesson.objects.values_list("type", flat=True)),
                         {"zoom_video", "text", "pdf", "slides", "quiz", "task", "zoom"})
        # har darsning materiali bor
        self.assertFalse([lesson for lesson in Lesson.objects.all() if lesson.material is None])
        # tekin kursda jonli dars va topshiriq yo'q
        free = Course.objects.get(access="open")
        self.assertFalse(Lesson.objects.filter(module__course=free, type__in=["zoom", "task"]).exists())
        self.assertEqual(free.price, 0)
        self.assertTrue(all(c.price > 0 for c in Course.objects.filter(access="group")))
        # har savolda bitta to'g'ri variant
        for question in ExamQuestion.objects.all():
            self.assertEqual(question.options.filter(is_correct=True).count(), 1)
        self.assertEqual(ExamOption.objects.count(), ExamQuestion.objects.count() * 4)
        self.assertTrue(all(pdf.page_count > 1 for pdf in LessonPdf.objects.all()))
        self.assertTrue(Slide.objects.exists())
        # yakuniy imtihon (10b): Speaking kursida — test + namunalar (rasmiy baho darajalardan)
        final = Course.objects.get(order=1).final_exam
        self.assertTrue(final.has_test and final.has_samples)
        self.assertEqual((final.bank.count(), final.samples.count()), (12, 5))
        self.assertTrue(all(s.expert_level in final.level_list and s.media.exists() for s in final.samples.all()))

        from apps.admissions.models import Application, CourseGroup
        from apps.learning.models import Enrollment
        self.assertEqual(CourseGroup.objects.count(), 6)            # + tugagan oqim (sertifikat)
        self.assertEqual(set(Application.objects.values_list("status", flat=True)), {"pending", "approved", "rejected"})
        self.assertEqual(Enrollment.objects.count(), 5)          # tekin kurs + 2 ta to'langan + tugagan oqimda 2
        from apps.payments.models import Invoice
        self.assertEqual(sorted(Invoice.objects.values_list("status", flat=True)),
                         ["cancelled", "paid", "paid", "pending"])
        # guruhlarda mentor, davom etayotgan guruhda jonli darslar va "joy to'ldi" bilan yopilgan ariza
        self.assertFalse(CourseGroup.objects.filter(mentors=None).exists())
        running = CourseGroup.objects.get(title__contains="davom etmoqda")
        sessions = running.live_sessions.order_by("lesson__module__order", "lesson__order")
        self.assertGreater(sessions.count(), 1)
        self.assertTrue(sessions[0].is_held)
        self.assertTrue(sessions[1].join_url)
        self.assertTrue(Application.objects.filter(group=running, closed_reason="full",
                                                   approved_at__isnull=False).exists())

        # davom etayotgan guruhda: 1-bo'lim o'tilgan, topshiriq tekshirishga, bitta yiqilgan urinish
        from apps.learning.models import ExamAttempt, QuizSubmission, TaskSubmission
        self.assertEqual(TaskSubmission.objects.count(), 2)
        self.assertTrue(QuizSubmission.objects.filter(passed=True).exists())
        self.assertEqual(list(ExamAttempt.objects.values_list("passed", flat=True)), [False])
        # mentorlar admin panelga email bilan kiradi; o'tkazilgan jonli darsda qatnashuv belgilangan
        from apps.learning.models import Attendance
        self.assertFalse(User.objects.filter(kind=Kind.STAFF, mentor_profile__isnull=False, email="").exists())
        self.assertEqual(list(Attendance.objects.values_list("attended", flat=True)), [True])

        # davom etayotgan guruh chati: mahkamlangan e'lon, javob berilgan va javobsiz savol
        from apps.discussions.models import Message
        from apps.discussions.services.chat import unanswered
        self.assertEqual(running.chat.messages.filter(pinned_at__isnull=False).count(), 1)
        self.assertEqual(unanswered(Message.objects.all()).count(), 1)

        from apps.certificates.models import Certificate
        from apps.learning.models import Enrollment
        certificate = Certificate.objects.get()                  # tugagan oqim: 1 ta berilgan, 1 ta "berilmaydi"
        self.assertTrue(certificate.pdf)
        self.assertTrue(certificate.group.chat.is_closed)
        self.assertEqual(Enrollment.objects.filter(group=certificate.group, certificate_decision="denied").count(), 1)

        body = APIClient().get("/api/v1/courses").json()
        self.assertEqual(len(body), 3)
        self.assertTrue(all(card["cover"] for card in body))

        with self.assertRaises(CommandError):   # ikkinchi marta --reset siz
            call_command("seed_demo", force=True)
        call_command("seed_demo", force=True, reset=True, stdout=io.StringIO())
        self.assertEqual(Course.objects.count(), 3)
