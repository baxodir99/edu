"""Boshlang'ich rollar (0002 va 0003 uchun; migratsiyada model importi yo'q — `apps.get_model`)."""
SUPER_ADMIN = "Super admin"
ALL = ("view", "create", "update", "delete")
DEFAULT_ROLES = {
    "Kontent menejeri": ("Kurslar, bo'limlar va darslarni tahrirlash.",
                         [("courses", a) for a in ALL] + [("content", a) for a in ALL]),
    "Moderator": ("Arizalar, talabalar va muhokamalar.",
                  [("applications", "view"), ("applications", "update"), ("candidates", "view"),
                   ("candidates", "update"), ("discussions", "view"), ("discussions", "update")]),
    "Moliyachi": ("To'lovlar va hisobotlar.",
                  [("payments", "view"), ("payments", "update"), ("applications", "view")]),
}


def create_roles(apps):
    Role = apps.get_model("staff", "Role")
    RolePermission = apps.get_model("staff", "RolePermission")
    Role.objects.get_or_create(name=SUPER_ADMIN, defaults={"locked": True,
                                                            "description": "Bosh admin: hamma narsa."})
    for name, (description, perms) in DEFAULT_ROLES.items():
        role, created = Role.objects.get_or_create(name=name, defaults={"description": description})
        if created:
            RolePermission.objects.bulk_create(
                [RolePermission(role=role, resource=r, action=a) for r, a in perms])
