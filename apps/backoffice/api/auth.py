"""Kirish: email kod (asosiy) yoki parol; tokenlar; `/me`."""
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
    return Response({"user": me_body(user), **service.issue_tokens(user)})


class EmailSendInput(serializers.Serializer):
    email = serializers.EmailField()


class EmailVerifyInput(serializers.Serializer):
    session_id = serializers.UUIDField()
    email = serializers.EmailField()
    code = serializers.CharField(max_length=12)


class LoginInput(serializers.Serializer):
    login = serializers.CharField(max_length=254, help_text="Telefon (998XXXXXXXXX) yoki email")
    password = serializers.CharField(trim_whitespace=False)


class RefreshInput(serializers.Serializer):
    refresh = serializers.CharField()


TOKENS = inline_serializer("AdminTokens", {"access": serializers.CharField(), "refresh": serializers.CharField()})
SIGNED_IN = inline_serializer("AdminSignedIn", {"user": serializers.JSONField(), "access": serializers.CharField(),
                                                "refresh": serializers.CharField()})


class EmailSendView(PublicView):
    @extend_schema(request=EmailSendInput, tags=TAG, summary="Emailga kirish kodi",
                   description="Email xodimlarda bo'lmasa ham javob bir xil (xat ketmaydi).",
                   responses=inline_serializer("AdminCodeSent", {
                       "session_id": serializers.UUIDField(), "expires_in": serializers.IntegerField(),
                       "retry_after": serializers.IntegerField()}))
    def post(self, request):
        data = validated(EmailSendInput, request.data)
        record = service.send_code(data["email"], ip=client_ip(request))
        return Response({"session_id": record.id, "expires_in": int(service.CODE_TTL.total_seconds()),
                         "retry_after": service.RESEND_AFTER})


class EmailVerifyView(PublicView):
    @extend_schema(request=EmailVerifyInput, responses=SIGNED_IN, tags=TAG, summary="Kodni tasdiqlash → tokenlar")
    def post(self, request):
        data = validated(EmailVerifyInput, request.data)
        user = service.verify_code(data["session_id"], data["email"], data["code"])
        return _signed_in(request, user, "email kod")


class LoginView(PublicView):
    @extend_schema(request=LoginInput, responses=SIGNED_IN, tags=TAG, summary="Telefon/email + parol")
    def post(self, request):
        data = validated(LoginInput, request.data)
        user = service.password_login(data["login"], data["password"], ip=client_ip(request))
        return _signed_in(request, user, "parol")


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
