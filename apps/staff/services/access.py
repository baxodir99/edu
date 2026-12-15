"""Xodim nimani qila oladi va qaysi guruhlarda (foydalanuvchi qarori, 2026-12-15).

Ikki manba:
1. **Rol** (`RolePermission`, "bo'lim.amal") — HAMMA guruhga amal qiladi. Super admin (`role.locked`
   yoki Django `is_superuser`) — hammasi.
2. **Mentorlik** — rol emas: xodim guruhga mentor qilib biriktirilsa (`CourseGroup.mentors`), shu
   guruhlarda `MENTOR_PERMISSIONS` ochiladi (ko'radi, baholaydi, jonli dars, chat). Guruh sozlamasini
   (o'rin, sana) o'zgartirish — faqat rol bilan.

Guruhga bog'liq bo'limlarda (`GROUP_RESOURCES`) ro'yxat/obyekt shu qoidaga ko'ra kesiladi: rol ruxsati
bo'lsa — hamma guruh, faqat mentorlik bo'lsa — o'z guruhlari, aks holda — hech narsa (view 403 beradi).
"""
from apps.accounts.models import Kind

MENTOR_PERMISSIONS = frozenset({
    "groups.view", "candidates.view", "tasks.view", "tasks.update", "live.view", "live.update",
    "discussions.view", "discussions.create", "discussions.update",
})
GROUP_RESOURCES = frozenset({"groups", "candidates", "tasks", "live", "discussions"})


def is_staff(user):
    return bool(user and user.is_authenticated and user.is_active and user.kind == Kind.STAFF)


def is_super(user):
    return is_staff(user) and (user.is_superuser or bool(user.role_id and user.role.locked))


def role_permissions(user):
    """Roldagi {"groups.view", ...} — so'rov davomida foydalanuvchi obyektida keshlanadi."""
    cached = getattr(user, "_staff_perms", None)
    if cached is not None:
        return cached
    if not is_staff(user) or not user.role_id:
        perms = set()
    else:
        perms = {f"{resource}.{action}" for resource, action in
                 user.role.permissions.values_list("resource", "action")}
    user._staff_perms = perms
    return perms


def is_mentor(user):
    cached = getattr(user, "_is_mentor", None)
    if cached is None:
        cached = user._is_mentor = is_staff(user) and user.mentored_groups.exists()
    return cached


def _global(user, perm):
    return is_super(user) or perm in role_permissions(user)


def has_perm(user, resource, action):
    perm = f"{resource}.{action}"
    return _global(user, perm) or (perm in MENTOR_PERMISSIONS and is_mentor(user))


def all_permissions(user):
    """`/me` uchun: amaldagi ruxsatlar (rol + mentorlik). Super admin'ga matritsaning hammasi."""
    from ..models import Action, Resource

    if is_super(user):
        return sorted(f"{r}.{a}" for r in Resource.values for a in Action.values)
    perms = set(role_permissions(user))
    if is_mentor(user):
        perms |= MENTOR_PERMISSIONS
    return sorted(perms)


def group_ids(user, resource, action="view"):
    """Ko'rinadigan guruhlar: None — hammasi; aks holda id'lar so'rovi (mentorlik) yoki bo'sh ro'yxat."""
    perm = f"{resource}.{action}"
    if _global(user, perm):
        return None
    if perm in MENTOR_PERMISSIONS and is_staff(user):
        return user.mentored_groups.values("pk")
    return []


def scope(queryset, user, field, resource, action="view"):
    """`field` — querysetdan guruhga yo'l: guruhlar uchun "pk", o'qishlar uchun "group" va h.k."""
    ids = group_ids(user, resource, action)
    if ids is None:
        return queryset
    return queryset.filter(**{f"{field}__in": ids})


def mentor_group_ids(user):
    return list(user.mentored_groups.values_list("pk", flat=True)) if is_staff(user) else []
