"""Foydalanuvchilar va xodimlar (admin panel, 9d): bloklash, xodim qo'shish/o'zgartirish, parol, rollar.

Qoidalar:
- xodimni admin o'zi qo'shadi (taklif SMS/2FA yo'q — foydalanuvchi qarori); kirish — email kod yoki parol;
- "Super admin" rolini faqat super admin beradi/oladi; super adminni faqat super admin bloklaydi/o'zgartiradi;
- oxirgi faol super adminni bloklab yoki rolini olib bo'lmaydi; o'zini bloklab bo'lmaydi;
- bloklanganda hamma tokenlari bekor qilinadi (access ham darhol ishlamaydi — `is_active`).
"""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import Kind, User, phone_validator
from apps.authentication.services.accounts import revoke_all_tokens
from apps.common.exceptions import ApiError

from ..models import Action, Resource, Role, RolePermission
from . import access


def _error(code, message, http=status.HTTP_422_UNPROCESSABLE_ENTITY, **extra):
    return ApiError(code, message, status_code=http, **extra)


def invalid(message, field):
    return ApiError("validation_error", message, status_code=status.HTTP_400_BAD_REQUEST, fields={field: [message]})


def _supers():
    return User.objects.filter(kind=Kind.STAFF, is_active=True).filter(Q(role__locked=True) | Q(is_superuser=True))


def _is_super(user):
    """Rol bo'yicha (faol-faolmasligidan qat'i nazar)."""
    return user.kind == Kind.STAFF and (user.is_superuser or bool(user.role_id and user.role.locked))


def _guard_super(actor, target):
    if _is_super(target) and not access.is_super(actor):
        raise _error("forbidden", "Super adminni faqat super admin o'zgartiradi.", status.HTTP_403_FORBIDDEN)


# ── bloklash ──

def block(user, actor, reason):
    if user.pk == actor.pk:
        raise _error("not_allowed", "O'zingizni bloklab bo'lmaydi.")
    _guard_super(actor, user)
    if _is_super(user) and _supers().exclude(pk=user.pk).count() == 0:
        raise _error("not_allowed", "Oxirgi super adminni bloklab bo'lmaydi.")
    if not user.is_active:
        return False
    with transaction.atomic():
        user.is_active, user.blocked_at, user.blocked_reason = False, timezone.now(), reason[:255]
        user.save(update_fields=["is_active", "blocked_at", "blocked_reason"])
        revoke_all_tokens(user)
    return True


def unblock(user, actor):
    _guard_super(actor, user)
    if user.is_active:
        return False
    user.is_active, user.blocked_at, user.blocked_reason = True, None, ""
    user.save(update_fields=["is_active", "blocked_at", "blocked_reason"])
    return True


# ── xodimlar ──

def _role(role_id, actor):
    if role_id is None:
        return None
    role = Role.objects.filter(pk=role_id).first()
    if role is None:
        raise invalid("Rol topilmadi.", "roleId")
    if role.locked and not access.is_super(actor):
        raise _error("forbidden", "Super admin rolini faqat super admin beradi.", status.HTTP_403_FORBIDDEN)
    return role


def _set_password(user, password):
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise ApiError("validation_error", error.messages[0], status_code=status.HTTP_400_BAD_REQUEST,
                       fields={"password": error.messages}) from None
    user.set_password(password)


def _check_email(email, exclude=None):
    email = (email or "").strip().lower()
    if email and User.objects.filter(kind=Kind.STAFF, email__iexact=email).exclude(pk=exclude).exists():
        raise _error("email_taken", "Bu email boshqa xodimda bor.")
    return email


def create_staff(data, actor):
    phone = data["phone"]
    try:
        phone_validator(phone)
    except ValidationError:
        raise invalid("Telefon 998XXXXXXXXX ko'rinishida bo'lsin.", "phone") from None
    if User.objects.filter(phone=phone).exists():
        raise _error("phone_taken", "Bu telefon raqami bilan foydalanuvchi bor (talaba bo'lsa ham).")
    user = User(phone=phone, kind=Kind.STAFF, full_name=data["full_name"].strip(),
                email=_check_email(data.get("email")), role=_role(data.get("role_id"), actor))
    if data.get("password"):
        _set_password(user, data["password"])
    else:
        user.set_unusable_password()                   # email kod bilan kiradi
    user.save()
    return user


def update_staff(user, data, actor):
    _guard_super(actor, user)
    if "full_name" in data:
        user.full_name = data["full_name"].strip()
    if "email" in data:
        user.email = _check_email(data["email"], exclude=user.pk)
    if "role_id" in data:
        role = _role(data["role_id"], actor)
        losing_super = _is_super(user) and not user.is_superuser and not (role and role.locked)
        if losing_super and _supers().exclude(pk=user.pk).count() == 0:
            raise _error("not_allowed", "Oxirgi super adminning rolini olib bo'lmaydi.")
        user.role = role
    user.save()
    return user


def set_password(user, password, actor):
    _guard_super(actor, user)
    _set_password(user, password)
    user.save(update_fields=["password"])
    revoke_all_tokens(user)


# ── rollar ──

VALID_PERMS = {f"{r}.{a}" for r in Resource.values for a in Action.values}


def save_role(role, data):
    if role.locked:
        raise _error("not_allowed", "Super admin rolini o'zgartirib bo'lmaydi.")
    if "name" in data:
        name = data["name"].strip()
        if Role.objects.filter(name__iexact=name).exclude(pk=role.pk).exists():
            raise _error("name_taken", "Bunday nomli rol bor.")
        role.name = name
    if "description" in data:
        role.description = data["description"]
    perms = data.get("permissions")
    if perms is not None:
        unknown = sorted(set(perms) - VALID_PERMS)
        if unknown:
            raise invalid(f"Noma'lum ruxsat: {', '.join(unknown)}.", "permissions")
    with transaction.atomic():
        role.save()
        if perms is not None:
            role.permissions.all().delete()
            RolePermission.objects.bulk_create([
                RolePermission(role=role, resource=key.split(".")[0], action=key.split(".")[1])
                for key in sorted(set(perms))
            ])
    return role


def delete_role(role):
    if role.locked:
        raise _error("not_allowed", "Super admin rolini o'chirib bo'lmaydi.")
    staff = User.objects.filter(role=role).count()
    if staff:
        raise _error("role_in_use", "Rolda xodimlar bor — avval ularga boshqa rol bering.", staff=staff)
    role.delete()
