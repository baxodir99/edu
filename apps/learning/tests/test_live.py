"""Guruhdagi jonli darslar: qatorlar avtomatik, "O'tkazildi" belgisi, kim boshqaradi."""
from datetime import date, timedelta

from django.test import TestCase

from apps.accounts.models import Role, User
from apps.admissions.tests.factories import make_group
from apps.common.tests.helpers import PASSWORD, make_staff
from apps.courses.models import Lesson, LessonType, LessonZoom
from apps.courses.tests.factories import make_course

from ..models import LiveSession
from ..services import live


def add_live(module, title="Jonli dars", order=9):
    lesson = Lesson.objects.create(module=module, type=LessonType.ZOOM, title=title, order=order)
    LessonZoom.objects.create(lesson=lesson)
    return lesson


class LiveSessionTests(TestCase):
    def setUp(self):
        self.course = make_course()
        self.module = self.course.modules.first()
        self.live = add_live(self.module)

    def test_guruh_yaratilganda_har_jonli_darsga_qator(self):
        group = make_group(self.course)
        self.assertEqual(list(group.live_sessions.values_list("lesson", flat=True)), [self.live.pk])
        group.save()                                   # qayta saqlash — takror yaratmaydi
        self.assertEqual(group.live_sessions.count(), 1)

    def test_yangi_jonli_dars_faqat_tugamagan_guruhlarga(self):
        running = make_group(self.course, title="Davom etmoqda")
        finished = make_group(self.course, title="Tugagan", starts_on=date.today() - timedelta(days=90),
                              ends_on=date.today() - timedelta(days=1))
        finished.live_sessions.all().delete()
        second = add_live(self.module, title="Ikkinchi jonli", order=10)
        self.assertTrue(LiveSession.objects.filter(group=running, lesson=second).exists())
        self.assertFalse(LiveSession.objects.filter(group=finished, lesson=second).exists())
        # oddiy dars qator yaratmaydi
        Lesson.objects.create(module=self.module, type=LessonType.TEXT, title="Matn", order=11)
        self.assertEqual(running.live_sessions.count(), 2)

    def test_otkazildi_va_bekor(self):
        group = make_group(self.course)
        session = group.live_sessions.get()
        admin = make_staff()
        self.assertTrue(live.mark_held(session, admin))
        self.assertFalse(live.mark_held(session, admin))         # ikkinchi bosish — o'zgarmaydi
        session.refresh_from_db()
        self.assertTrue(session.is_held)
        self.assertEqual(session.held_by, admin)
        self.assertTrue(live.unmark_held(session))
        self.assertFalse(live.unmark_held(session))
        self.assertIsNone(session.held_by)

    def test_kim_boshqaradi(self):
        group = make_group(self.course)
        session = group.live_sessions.get()
        own = make_staff(phone="998935550001", role=Role.MENTOR)
        other = make_staff(phone="998935550002", role=Role.MENTOR)
        group.mentors.add(own)
        self.assertTrue(live.can_manage(make_staff(), session))
        self.assertTrue(live.can_manage(own, session))
        self.assertFalse(live.can_manage(other, session))


class LiveAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(phone="998930000004", password=PASSWORD)
        self.client.force_login(self.admin)
        course = make_course()
        add_live(course.modules.first())
        self.group = make_group(course)
        self.session = self.group.live_sessions.get()

    def test_sahifalar_ochiladi(self):
        for url in ("/admin/learning/livesession/", f"/admin/learning/livesession/{self.session.pk}/change/",
                    f"/admin/admissions/coursegroup/{self.group.pk}/change/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_royxatdan_otkazildi_amali(self):
        res = self.client.post("/admin/learning/livesession/", {
            "action": "mark_held", "_selected_action": [str(self.session.pk)]}, follow=True)
        self.assertEqual(res.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.held_by, self.admin)
        self.client.post("/admin/learning/livesession/", {
            "action": "unmark_held", "_selected_action": [str(self.session.pk)]})
        self.session.refresh_from_db()
        self.assertFalse(self.session.is_held)

    def test_sahifadagi_tugma(self):
        res = self.client.get(f"/admin/learning/livesession/{self.session.pk}/mark-held/",
                              HTTP_REFERER="/admin/learning/livesession/")
        self.assertEqual(res.status_code, 302)
        self.session.refresh_from_db()
        self.assertTrue(self.session.is_held)
