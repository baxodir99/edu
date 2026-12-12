import io
import tempfile
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Role, User

from ..management.commands import seed_demo
from ..models import Course, Lesson, Option, Question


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
        self.assertEqual(User.objects.filter(role=Role.MENTOR).count(), 3)
        self.assertEqual(set(Lesson.objects.values_list("kind", flat=True)),
                         {"video", "reading", "rating", "discussion", "homework", "live"})
        # tekin kursda jonli dars va baholash yo'q
        free = Course.objects.get(access="open")
        self.assertFalse(Lesson.objects.filter(module__course=free, kind__in=["live", "rating"]).exists())
        # har savolda bitta to'g'ri variant
        for question in Question.objects.all():
            self.assertEqual(question.options.filter(is_correct=True).count(), 1)
        self.assertEqual(Option.objects.count(), Question.objects.count() * 4)

        from apps.admissions.models import Application, CourseGroup
        from apps.learning.models import Enrollment
        self.assertEqual(CourseGroup.objects.count(), 4)
        self.assertEqual(set(Application.objects.values_list("status", flat=True)), {"pending", "approved", "rejected"})
        self.assertEqual(Enrollment.objects.count(), 2)          # tekin kurs + to'langan guruh
        from apps.payments.models import Invoice
        self.assertEqual(sorted(Invoice.objects.values_list("status", flat=True)), ["paid", "pending"])

        body = APIClient().get("/api/v1/courses").json()
        self.assertEqual(len(body), 3)
        self.assertTrue(all(card["cover"] for card in body))

        with self.assertRaises(CommandError):   # ikkinchi marta --reset siz
            call_command("seed_demo", force=True)
        call_command("seed_demo", force=True, reset=True, stdout=io.StringIO())
        self.assertEqual(Course.objects.count(), 3)
