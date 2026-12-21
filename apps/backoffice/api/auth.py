"""Kirish: email/telefon + parol → emailga kod → tasdiqlash (ikki bosqich); tokenlar; `/me`."""
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.common.limits import client_ip
from apps.staff.services import access, audit
from apps.staff.services import auth as service

from .common import IsAdminStaff, PublicView, StaffView, validated

TAG = ["admin: kirish"]


def me_body(user):
    return {
        "id": user.pk, "name": user.full_name, "phone": user.phone, "email": user.email,
        "role": {"id": user.role.pk, "name": user.role.name} if user.role_id else None,
        "super_admin": access.is_super(user),
        # amaldagi ruxsatlar: rol + (guruhga mentor bo'lsa) mentorlik — menyu shundan quriladi
        "permissions": access.all_permissions(user),            # ["groups.view", ...]
        # mentor bo'lgan guruhlar; rol ruxsati bo'lgan bo'limlarda baribir hamma guruh ko'rinadi
        "mentor_group_ids": access.mentor_group_ids(user),
    }


def _signed_in(request, user, how):
    audit.record(request, "auth.login", f"Admin panelga kirdi ({how})", user, actor=user)
    return Response({"code_required": False, "user": me_body(user), **service.issue_tokens(user)})


class EmailVerifyInput(serializers.Serializer):
    session_id = serializers.UUIDField()
    code = serializers.CharField(max_length=12)


class LoginInput(serializers.Serializer):
    login = serializers.CharField(max_length=254, help_text="Telefon (998XXXXXXXXX) yoki email")
    password = serializers.CharField(trim_whitespace=False)


class RefreshInput(serializers.Serializer):
    refresh = serializers.CharField()


TOKENS = inline_serializer("AdminTokens", {"access": serializers.CharField(), "refresh": serializers.CharField()})
SIGNED_IN = inline_serializer("AdminSignedIn", {
    "code_required": serializers.BooleanField(), "user": serializers.JSONField(), "access": serializers.CharField(),
    "refresh": serializers.CharField()})
LOGIN_RESULT = inline_serializer("AdminLoginResult", {
    "code_required": serializers.BooleanField(help_text="true — emailga kod ketdi, `/auth/email/verify` ga o'ting"),
    "session_id": serializers.UUIDField(required=False), "email": serializers.CharField(required=False),
    "expires_in": serializers.IntegerField(required=False), "retry_after": serializers.IntegerField(required=False),
    "user": serializers.JSONField(required=False), "access": serializers.CharField(required=False),
    "refresh": serializers.CharField(required=False)})


class LoginView(PublicView):
    @extend_schema(request=LoginInput, responses=LOGIN_RESULT, tags=TAG, summary="1-bosqich: email/telefon + parol",
                   description="Parol to'g'ri bo'lsa emailga 6 xonali kod ketadi: `{codeRequired: true, sessionId, email "
                               "(yashirilgan), expiresIn, retryAfter}`. Kodni qayta yuborish — shu so'rovni "
                               "`retryAfter` soniyadan keyin qayta yuborish. Serverda kod o'chirilgan bo'lsa "
                               "(`ADMIN_LOGIN_EMAIL_CODE=False`) — darhol `{codeRequired: false, user, access, refresh}`.")
    def post(self, request):
        data = validated(LoginInput, request.data)
        user, record = service.start_login(data["login"], data["password"], ip=client_ip(request))
        if record is None:
            return _signed_in(request, user, "parol")
        return Response({"code_required": True, "session_id": record.id, "email": service.mask_email(record.email),
                         "expires_in": int(service.CODE_TTL.total_seconds()), "retry_after": service.RESEND_AFTER})


class EmailVerifyView(PublicView):
    @extend_schema(request=EmailVerifyInput, responses=SIGNED_IN, tags=TAG,
                   summary="2-bosqich: emaildagi kod → tokenlar",
                   description="Kod 5 daqiqa amal qiladi, 3 marta noto'g'ri kiritilsa yaroqsiz (qayta login).")
    def post(self, request):
        data = validated(EmailVerifyInput, request.data)
        user = service.verify_code(data["session_id"], data["code"])
        return _signed_in(request, user, "parol + email kod")


class RefreshView(PublicView):
    @extend_schema(request=RefreshInput, responses=TOKENS, tags=TAG, summary="Tokenni yangilash",
                   description="Sessiya kirgandan 6 soat yashaydi — refresh uni uzaytirmaydi.")
    def post(self, request):
        return Response(service.refresh(validated(RefreshInput, request.data)["refresh"]))


class LogoutView(PublicView):
    @extend_schema(request=RefreshInput, responses={204: None}, tags=TAG, summary="Chiqish")
    def post(self, request):
        service.logout(validated(RefreshInput, request.data)["refresh"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(StaffView):
    permission_classes = [IsAdminStaff]

    @extend_schema(responses=inline_serializer("AdminMe", {"id": serializers.UUIDField()}), tags=TAG,
                   summary="Men: rol, ruxsatlar, ko'rinadigan guruhlar")
    def get(self, request):
        return Response(me_body(request.user))
