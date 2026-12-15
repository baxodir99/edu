"""Boshlang'ich rollar: "Super admin" (locked) va dizayndagi yordamchi rollar (apps/staff/roles.py).

Mentor — rol emas (guruhga biriktirish), shuning uchun bu yerda yo'q.
"""
from django.db import migrations

from apps.staff.migrations import _roles


def forward(apps, schema_editor):
    _roles.create_roles(apps)


class Migration(migrations.Migration):
    dependencies = [("staff", "0001_initial")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
