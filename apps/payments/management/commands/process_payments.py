"""To'lovlar bo'yicha davriy ish (cron, har 10 daqiqada):

1. billing'da ochilmay qolgan invoice'larni qayta ochish;
2. to'lanmaganlarini billing'dan tekshirish (to'langan → o'qishga yozish);
3. muddati (30 kun) o'tganlarni yopish → ariza rad etiladi;
4. qabuli tugagan yoki joyi to'lgan guruhlarda qolgan arizalarni rad etish.

    */10 * * * * cd /srv/edu/backend && flock -n /tmp/edu_payments.lock \
        venv/bin/python manage.py process_payments >> logs/payments.log 2>&1
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.payments.services import invoices


class Command(BaseCommand):
    help = "Invoice'larni ochish, tekshirish, muddati o'tganlarini va yopilgan guruhlarni yopish"

    def handle(self, *args, **options):
        started = timezone.localtime()
        opened = invoices.retry_unopened()
        paid, unpaid, errors = invoices.check_pending()
        expired = invoices.expire_overdue()
        closed = invoices.close_finished_groups()
        self.stdout.write(
            f"[{started:%Y-%m-%d %H:%M}] ochildi: {opened}, to'landi: {paid}, kutilmoqda: {unpaid}, "
            f"xato: {errors}, muddati o'tdi: {expired}, guruh yopilib rad etildi: {closed}"
        )
