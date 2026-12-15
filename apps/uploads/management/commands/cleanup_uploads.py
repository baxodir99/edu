"""Biriktirilmagan va 24 soatdan eski yuklangan fayllarni o'chiradi (cron, kuniga bir marta):

    30 3 * * * cd /srv/edu/backend && venv/bin/python manage.py cleanup_uploads >> logs/uploads.log 2>&1
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.uploads.services import files


class Command(BaseCommand):
    help = "Biriktirilmagan eski fayllarni o'chirish"

    def handle(self, *args, **options):
        self.stdout.write(f"[{timezone.localtime():%Y-%m-%d %H:%M}] o'chirildi: {files.cleanup()}")
