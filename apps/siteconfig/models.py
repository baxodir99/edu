"""Platforma sozlamalari (dizayn: "Sozlamalar" — o'quv qoidalari). Bitta qator (pk=1).

Faqat STANDART qiymatlar: yangi video/kichik test/bo'lim testi yaratilganda shulardan olinadi; mavjudlari
o'zgarmaydi (har biri o'z sozlamasini saqlaydi). Dizayndagi "3-urinishdan keyin to'xtatish", "videoni
tezlashtirishni taqiqlash" (bizda `no_seek` darsda), Telegram — yo'q. Talabaga bildirishnomalar — 10c
(`apps/notifications`; bu yerda faqat jonli dars eslatmasi vaqti).
"""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

PCT = [MinValueValidator(1), MaxValueValidator(100)]


class SiteConfig(models.Model):
    video_min_watch_pct = models.PositiveIntegerField("video: kamida ko'rish (%)", default=95, validators=PCT)
    quiz_pass_score = models.PositiveIntegerField("kichik test: o'tish bali (%)", default=70, validators=PCT)
    exam_question_count = models.PositiveIntegerField("bo'lim testi: savollar soni", default=25,
                                                      validators=[MinValueValidator(1)])
    exam_time_limit_min = models.PositiveIntegerField("bo'lim testi: vaqt (daqiqa)", default=30,
                                                      validators=[MinValueValidator(1)])
    exam_attempts = models.PositiveIntegerField("bo'lim testi: urinishlar", default=3,
                                                validators=[MinValueValidator(1)])
    exam_pass_score = models.PositiveIntegerField("bo'lim testi: o'tish bali (%)", default=70, validators=PCT)
    live_link_before_min = models.PositiveIntegerField(
        "jonli dars havolasi ochilishi (daqiqa oldin)", default=0, validators=[MaxValueValidator(1440)],
        help_text="0 — havola doim ko'rinadi (vaqt qo'yilmagan bo'lsa ham).")
    live_reminder_min = models.PositiveIntegerField(
        "jonli dars eslatmasi (daqiqa oldin)", default=60, validators=[MaxValueValidator(1440)],
        help_text="Talabalarga sayt + SMS eslatma (cron `send_live_reminders`). 0 — yuborilmaydi.")
    task_late_hours = models.PositiveIntegerField(
        "topshiriq tekshiruvi kechikdi (soat)", default=48, validators=[MinValueValidator(1)],
        help_text="Bosh sahifada \"kechikkan\" deb ko'rsatiladi.")
    # Sertifikat (10a). Raqamlar registration'dagi "MO" bilan to'qnashmasligi uchun edu'ga alohida katta oraliq.
    certificate_number_start = models.PositiveBigIntegerField(
        "sertifikat raqami: oraliq boshi", default=100000,
        help_text="Keyingi raqam = max(shu son, eng katta berilgan raqam) + 1. Yil bilan nollanmaydi (MO 100001…).")
    certificate_register_start = models.PositiveIntegerField(
        "qayd raqami: oraliq boshi", default=100000,
        help_text="Har yil alohida: max(shu son, shu yil berilgan eng katta qayd raqami) + 1.")
    certificate_signer_title = models.CharField("sertifikat: rahbar lavozimi", max_length=100, default="Boshliq",
                                                blank=True)
    certificate_signer_name = models.CharField("sertifikat: rahbar F.I.Sh.", max_length=100, blank=True,
                                               default="Lutfiyev N.G'",
                                               help_text="Imzo o'rnida QR kod turadi (registration'dagidek).")
    updated_at = models.DateTimeField("o'zgartirilgan", auto_now=True)

    class Meta:
        verbose_name = "sozlamalar"
        verbose_name_plural = "sozlamalar"

    def __str__(self):
        return "Platforma sozlamalari"
