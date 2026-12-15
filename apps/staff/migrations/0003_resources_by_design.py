"""Ruxsat bo'limlari dizayn bo'yicha; "Mentor" roli olib tashlanadi (mentorlik — guruhga biriktirish).

Yangi bazada deyarli hech narsa qilmaydi; 9a ning oldingi ko'rinishi qo'llangan bazani tuzatadi:
- "Mentor" rolidagi xodimlar rolsiz qoladi (guruhlardagi mentorligi saqlanadi), rol o'chiriladi;
- `students` → `candidates` va `tasks` (topshiriqlar alohida bo'lim bo'ldi);
- dizayndagi boshlang'ich rollar yo'q bo'lsa yaratiladi.
"""
from django.db import migrations, models

from apps.staff.migrations import _roles


def forward(apps, schema_editor):
    Role = apps.get_model("staff", "Role")
    RolePermission = apps.get_model("staff", "RolePermission")
    User = apps.get_model("accounts", "User")
    mentor = Role.objects.filter(name="Mentor", locked=False).first()
    if mentor:
        User.objects.filter(role=mentor).update(role=None)
        mentor.delete()
    for perm in RolePermission.objects.filter(resource="students"):
        for resource in ("candidates", "tasks"):
            RolePermission.objects.get_or_create(role_id=perm.role_id, resource=resource, action=perm.action)
        perm.delete()
    _roles.create_roles(apps)


class Migration(migrations.Migration):

    dependencies = [
        ('staff', '0002_default_roles'),
        ('accounts', '0002_kind_and_dynamic_role'),
    ]

    operations = [
        migrations.AlterField(
            model_name='rolepermission',
            name='resource',
            field=models.CharField(choices=[('applications', 'Arizalar'), ('candidates', "Talabalar (o'qish, progress, SMS, guruhni almashtirish, qo'shimcha urinish)"), ('groups', 'Guruhlar'), ('live', 'Zoom darslar va qatnashuv'), ('tasks', 'Topshiriqlarni tekshirish'), ('discussions', 'Muhokamalar (guruh chati)'), ('courses', 'Kurslar'), ('content', "Kontent: bo'limlar, darslar, testlar"), ('payments', "To'lovlar"), ('staff', 'Xodimlar, rollar, amallar jurnali'), ('settings', 'Sozlamalar')], max_length=16, verbose_name="bo'lim"),
        ),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
