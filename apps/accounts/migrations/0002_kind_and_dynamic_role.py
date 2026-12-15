"""`role` (nomzod/mentor/admin) → `kind` (nomzod/xodim) + dinamik `role` (staff.Role).

Eski admin → "Super admin"; eski mentor → rolsiz xodim (mentorlik — guruhga biriktirish, rol emas).
Xodim emaili kichik harfga.
"""
import django.db.models.deletion
from django.db import migrations, models


def forward(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Role = apps.get_model("staff", "Role")
    super_admin = Role.objects.get(locked=True)
    for user in User.objects.filter(kind__in=("admin", "mentor")):
        user.role = super_admin if user.kind == "admin" else None
        user.kind = "staff"
        user.email = (user.email or "").strip().lower()
        user.save(update_fields=["kind", "role", "email"])


def backward(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for user in User.objects.filter(kind="staff").select_related("role"):
        user.kind = "admin" if (user.role_id and user.role.locked) or user.is_superuser else "mentor"
        user.save(update_fields=["kind"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("staff", "0002_default_roles"),
    ]

    operations = [
        migrations.RenameField(model_name="user", old_name="role", new_name="kind"),
        migrations.AddField(
            model_name="user",
            name="role",
            field=models.ForeignKey(blank=True, help_text="Faqat xodimda: admin panelda nimani ko'ra va qila olishi.",
                                    null=True, on_delete=django.db.models.deletion.PROTECT, related_name="users",
                                    to="staff.role", verbose_name="rol"),
        ),
        migrations.RunPython(forward, backward),
        migrations.AlterField(
            model_name="user",
            name="kind",
            field=models.CharField(choices=[("candidate", "Nomzod"), ("staff", "Xodim")], default="candidate",
                                   max_length=16, verbose_name="turi"),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(condition=models.Q(("kind", "staff"), models.Q(("email", ""), _negated=True)),
                                               fields=("email",), name="unique_staff_email"),
        ),
    ]
