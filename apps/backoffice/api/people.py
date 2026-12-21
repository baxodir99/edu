"""Foydalanuvchilar (talabalar + xodimlar bitta ro'yxatda), xodimlar, rollar — `staff` bo'limi.

Shaxsiy ma'lumot ro'yxat va profilda NIQOBLANGAN (JShShIR `3•••••••••••21`,
pasport `AD •••••63`).
Qarorlar: taklif SMS, SMS 2FA, OneID — yo'q; xodimni admin qo'shadi (email kod yoki parol bilan kiradi).
"""
import io

from django.db.models import Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.accounts.models import Kind, User
from apps.learning.models import Enrollment
from apps.staff.models import Action, AuditLog, Resource, Role
from apps.staff.services import access, audit, people

from .common import StaffView, get_or_404, page, ref, sort, uuid_param, validated

TAG = ["admin: foydalanuvchilar"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def mask_pinfl(value):
    return f"{value[0]}{'•' * 11}{value[-2:]}" if value and len(value) == 14 else None


def mask_passport(series, number):
    return f"{series} •••••{number[-2:]}" if series and number else None


def role_ref(role):
    return {"id": role.pk, "name": role.name, "locked": role.locked} if role else None


def user_row(user):
    citizen = getattr(user, "citizen", None)
    return {
        "id": user.pk, "name": user.full_name, "phone": user.phone, "email": user.email or None, "kind": user.kind,
        "role": role_ref(user.role), "super_admin": user.kind == Kind.STAFF and (
            user.is_superuser or bool(user.role_id and user.role.locked)),
        "active": user.is_active, "blocked_at": user.blocked_at, "blocked_reason": user.blocked_reason or None,
        "pinfl": mask_pinfl(citizen.pinfl) if citizen else None,
        "mentor_groups": getattr(user, "n_mentor_groups", None), "enrollments": getattr(user, "n_enrollments", None),
        "last_login": user.last_login, "created_at": user.date_joined,
    }


def _users():
    return User.objects.select_related("role", "citizen").annotate(
        n_mentor_groups=Count("mentored_groups", distinct=True), n_enrollments=Count("enrollments", distinct=True))


def _filtered(request):
    qs, params = _users(), request.query_params
    if (q := (params.get("q") or "").strip()):
        qs = qs.filter(Q(full_name__icontains=q) | Q(phone__contains=q) | Q(email__icontains=q)
                       | Q(citizen__pinfl=q))
    if (role := uuid_param(request, "roleId")):
        qs = qs.filter(role_id=role)
    counts = {"all": qs.count(), "candidates": qs.filter(kind=Kind.CANDIDATE).count(),
              "staff": qs.filter(kind=Kind.STAFF).count(), "blocked": qs.filter(is_active=False).count()}
    if params.get("kind") in Kind.values:
        qs = qs.filter(kind=params["kind"])
    if params.get("status") == "active":
        qs = qs.filter(is_active=True)
    elif params.get("status") == "blocked":
        qs = qs.filter(is_active=False)
    qs = sort(request, qs, {"name": "full_name", "createdAt": "date_joined", "lastLogin": "last_login"},
              ("-date_joined",))
    return qs, counts


FILTERS = [OpenApiParameter("kind", description="candidate | staff"), OpenApiParameter("roleId"),
           OpenApiParameter("status", description="active | blocked"),
           OpenApiParameter("q", description="ism, telefon, email yoki to'liq JShShIR"),
           OpenApiParameter("sort", description="name, createdAt, lastLogin")]


class UserListView(StaffView):
    resource = "staff"

    @extend_schema(parameters=[*FILTERS, OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Foydalanuvchilar (`counts`: all, candidates, staff, blocked)",
                   operation_id="admin_users_list")
    def get(self, request):
        qs, counts = _filtered(request)
        response = page(request, qs, lambda rows: [user_row(u) for u in rows])
        response.data["counts"] = counts
        return response


class UserExportView(StaffView):
    resource = "staff"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Excel (filtrlar bilan; JShShIR niqoblangan)",
                   responses={(200, XLSX): bytes})
    def get(self, request):
        from openpyxl import Workbook
        from openpyxl.styles import Font

        qs, _ = _filtered(request)
        book = Workbook()
        sheet = book.active
        sheet.title = "Foydalanuvchilar"
        sheet.append(["F.I.Sh.", "Telefon", "Email", "Turi", "Rol", "JShShIR", "Holati", "Oxirgi kirish",
                      "Ro'yxatdan o'tgan"])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        local = lambda value: value.astimezone().replace(tzinfo=None) if value else None   # noqa: E731
        for user in qs[:20000]:
            row = user_row(user)
            sheet.append([row["name"], row["phone"], row["email"], user.get_kind_display(),
                          row["role"]["name"] if row["role"] else "", row["pinfl"] or "",
                          "Faol" if user.is_active else "Bloklangan", local(user.last_login),
                          local(user.date_joined)])
        buffer = io.BytesIO()
        book.save(buffer)
        audit.record(request, "user.export", f"Foydalanuvchilar ro'yxatini yuklab oldi ({qs.count()} ta)")
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response["Content-Disposition"] = 'attachment; filename="foydalanuvchilar.xlsx"'
        return response


def user_detail(user):
    user = _users().get(pk=user.pk)
    citizen = getattr(user, "citizen", None)
    body = user_row(user)
    body["citizen"] = None if citizen is None else {
        "last_name": citizen.last_name, "first_name": citizen.first_name, "middle_name": citizen.middle_name,
        "birth_date": citizen.birth_date, "pinfl": mask_pinfl(citizen.pinfl),
        "passport": mask_passport(citizen.passport_series, citizen.passport_number),
        "verified_at": citizen.verified_at, "source": "IIV",
    }
    body["mentor_group_list"] = [{**ref(g), "course": ref(g.course)} for g in
                                 user.mentored_groups.select_related("course").order_by("-starts_on")]
    body["enrollment_list"] = [{"id": e.pk, "course": ref(e.course), "group": ref(e.group), "status": e.status,
                                "enrolled_at": e.created_at} for e in
                               Enrollment.objects.filter(user=user).select_related("course", "group")]
    body["permissions"] = access.all_permissions(user) if user.kind == Kind.STAFF else []
    body["recent_actions"] = [{"action": a.action, "summary": a.summary, "created_at": a.created_at}
                              for a in AuditLog.objects.filter(actor=user).order_by("-created_at")[:10]]
    return body


class UserDetailView(StaffView):
    resource = "staff"

    @extend_schema(tags=TAG, summary="Profil: shaxsiy ma'lumot (niqoblangan), rol, guruhlar, o'qishlar, "
                                     "so'nggi amallar")
    def get(self, request, pk):
        return Response(user_detail(get_or_404(User.objects.all(), pk, "Foydalanuvchi topilmadi.")))


class BlockInput(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


class UserBlockView(StaffView):
    resource = "staff"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=BlockInput, tags=TAG, summary="Bloklash (kira olmaydi, sessiyalari bekor)")
    def post(self, request, pk):
        user = get_or_404(User.objects.select_related("role"), pk, "Foydalanuvchi topilmadi.")
        reason = validated(BlockInput, request.data)["reason"]
        if people.block(user, request.user, reason):
            audit.record(request, "user.block", f"Blokladi: {user.full_name or user.phone} — {reason}", user)
        return Response(user_detail(user))

    @extend_schema(request=None, tags=TAG, summary="Blokdan chiqarish")
    def delete(self, request, pk):
        user = get_or_404(User.objects.select_related("role"), pk, "Foydalanuvchi topilmadi.")
        if people.unblock(user, request.user):
            audit.record(request, "user.unblock", f"Blokdan chiqardi: {user.full_name or user.phone}", user)
        return Response(user_detail(user))


# ── xodimlar ──

class StaffCreateInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=12)
    email = serializers.EmailField(required=False, allow_blank=True)
    role_id = serializers.UUIDField(required=False, allow_null=True)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)


class StaffUpdateInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=255, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    role_id = serializers.UUIDField(required=False, allow_null=True)


class PasswordInput(serializers.Serializer):
    password = serializers.CharField(trim_whitespace=False)


def _staff(pk):
    return get_or_404(User.objects.filter(kind=Kind.STAFF).select_related("role"), pk, "Xodim topilmadi.")


class StaffCreateView(StaffView):
    resource = "staff"

    @extend_schema(request=StaffCreateInput, tags=TAG,
                   summary="Xodim qo'shish (rolsiz ham bo'ladi — guruhga mentor qilib biriktiriladi)",
                   description="Email va parol majburiy: kirish — parol, keyin emailga kod.")
    def post(self, request):
        data = validated(StaffCreateInput, request.data)
        for field, message in (("email", "Email kerak — kirish kodi shu yerga keladi."),
                               ("password", "Parol kerak — xodim parol bilan kiradi.")):
            if not data.get(field):
                raise people.invalid(message, field)
        user = people.create_staff(data, request.user)
        audit.record(request, "staff.create", f"Xodim qo'shdi: {user.full_name} ({user.phone})", user,
                     role=user.role.name if user.role else None)
        return Response(user_detail(user), status=status.HTTP_201_CREATED)


class StaffDetailView(StaffView):
    resource = "staff"

    @extend_schema(request=StaffUpdateInput, tags=TAG, summary="Xodim: ism, email, rol (`roleId: null` — rolsiz)")
    def patch(self, request, pk):
        user = _staff(pk)
        data = validated(StaffUpdateInput, request.data, partial=True)
        people.update_staff(user, data, request.user)
        audit.record(request, "staff.update", f"Xodimni o'zgartirdi: {user.full_name}", user, fields=sorted(data))
        return Response(user_detail(user))


class StaffPasswordView(StaffView):
    resource = "staff"
    actions = {"post": "update"}

    @extend_schema(request=PasswordInput, tags=TAG, summary="Parol o'rnatish (sessiyalari bekor bo'ladi)",
                   responses={204: None})
    def post(self, request, pk):
        user = _staff(pk)
        people.set_password(user, validated(PasswordInput, request.data)["password"], request.user)
        audit.record(request, "staff.password", f"Parol o'rnatdi: {user.full_name}", user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── rollar ──

def role_body(role):
    return {"id": role.pk, "name": role.name, "description": role.description, "locked": role.locked,
            "staff": getattr(role, "n_staff", None),
            "permissions": sorted(f"{r}.{a}" for r, a in role.permissions.values_list("resource", "action"))
            if not role.locked else sorted(people.VALID_PERMS)}


class RoleInput(serializers.Serializer):
    name = serializers.CharField(max_length=64)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True)
    permissions = serializers.ListField(child=serializers.CharField(max_length=32), required=False)


def _roles():
    return Role.objects.annotate(n_staff=Count("users", filter=Q(users__kind=Kind.STAFF)))


class RoleListView(StaffView):
    resource = "staff"

    @extend_schema(tags=TAG, summary="Rollar (ruxsatlar matritsasi) + bo'limlar va amallar nomlari",
                   operation_id="admin_roles_list")
    def get(self, request):
        return Response({
            "items": [role_body(role) for role in _roles()],
            "resources": [{"key": key, "label": label} for key, label in Resource.choices],
            "actions": [{"key": key, "label": label} for key, label in Action.choices],
        })

    @extend_schema(request=RoleInput, tags=TAG, summary="Yangi rol (`permissions`: [\"groups.view\", ...])")
    def post(self, request):
        role = people.save_role(Role(), validated(RoleInput, request.data))
        audit.record(request, "role.create", f"Rol yaratdi: {role.name}", role)
        return Response(role_body(_roles().get(pk=role.pk)), status=status.HTTP_201_CREATED)


class RoleDetailView(StaffView):
    resource = "staff"

    @extend_schema(request=RoleInput, tags=TAG, summary="Rolni o'zgartirish (`permissions` — to'liq ro'yxat)")
    def patch(self, request, pk):
        role = get_or_404(Role.objects.all(), pk, "Rol topilmadi.")
        data = validated(RoleInput, request.data, partial=True)
        people.save_role(role, data)
        audit.record(request, "role.update", f"Rolni o'zgartirdi: {role.name}", role,
                     permissions=data.get("permissions"))
        return Response(role_body(_roles().get(pk=role.pk)))

    @extend_schema(tags=TAG, summary="Rolni o'chirish (xodim biriktirilmagan bo'lsa)", responses={204: None})
    def delete(self, request, pk):
        role = get_or_404(Role.objects.all(), pk, "Rol topilmadi.")
        name = role.name
        people.delete_role(role)
        audit.record(request, "role.delete", f"Rolni o'chirdi: {name}", None, role_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)
