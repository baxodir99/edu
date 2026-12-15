"""`seed_demo` uchun: davom etayotgan guruh chati — mahkamlangan e'lon, savol-javob, javobsiz savol.

Guruhda bitta talaba (joy 1 ta), shuning uchun shikoyat namunasi yo'q (o'z xabariga shikoyat qilib bo'lmaydi).
Matnlar to'qima.
"""
from datetime import timedelta

from django.utils import timezone

from apps.admissions.models import CourseGroup

from .models import Message
from .services import chat as service


def _at(message, when):
    Message.objects.filter(pk=message.pk).update(created_at=when, updated_at=when)


def seed():
    group = CourseGroup.objects.filter(title__contains="davom etmoqda").prefetch_related("mentors").first()
    if group is None:
        return None
    mentor = group.mentors.first()
    enrollment = group.enrollments.select_related("user").first()
    if mentor is None or enrollment is None:
        return None
    student, chat, now = enrollment.user, service.chat_of(group), timezone.now()

    welcome = service.post(chat, mentor, "Assalomu alaykum! Guruh chatiga xush kelibsiz. Savollaringizni shu yerda "
                                         "yozing, har kuni kechqurun javob beraman. Jonli dars havolasi darsdan "
                                         "15 daqiqa oldin ochiladi.")
    service.set_pinned(welcome, mentor, True)
    _at(welcome, now - timedelta(days=13))

    question = service.post(chat, student, "1-bo'lim topshirig'ida B2 va C1 darajasini qanday farqlash kerak? "
                                           "Rubrikada ikkalasi ham o'xshash yozilgan.")
    _at(question, now - timedelta(days=6, hours=3))
    answer = service.post(chat, mentor, "Asosiy farq — fikrni rivojlantirish va bog'lovchi vositalarda. C1 da "
                                        "javob izchil va misollar bilan to'liq ochiladi. Rubrikaning 3-mezonini "
                                        "qayta ko'rib chiqing.", reply_to_id=question.pk)
    _at(answer, now - timedelta(days=6, hours=1))
    thanks = service.post(chat, student, "Rahmat, tushunarli bo'ldi.", reply_to_id=answer.pk)
    _at(thanks, now - timedelta(days=6))

    open_question = service.post(chat, student, "Jonli dars yozuvini qayerdan ko'rsam bo'ladi? Darsga qo'shila "
                                                "olmagan edim.")
    _at(open_question, now - timedelta(hours=5))
    return chat
