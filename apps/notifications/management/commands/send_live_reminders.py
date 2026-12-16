"""Cron (har 5 daqiqada, `flock` bilan): jonli dars eslatmalari — Sozlamalardagi `live_reminder_min`."""
from django.core.management.base import BaseCommand

from ...services import notify


class Command(BaseCommand):
    help = "Jonli dars boshlanishidan oldin talabalarga eslatma (sayt + SMS)."

    def handle(self, *args, **options):
        count = notify.live_reminders()
        self.stdout.write(f"Eslatmalar: {count}")
