from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.serializers import UserSerializer
from apps.common.limits import client_ip
from apps.staff.services import auth as staff_auth

from ..services import accounts, captcha, citizen, phone_codes
from . import serializers as s


class PublicView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


def _auth_result(user, status_code=status.HTTP_200_OK):
    return Response({"user": UserSerializer(user).data, **accounts.issue_tokens(user)},
                    status=status_code)


class CaptchaView(PublicView):
    @extend_schema(responses=s.CaptchaSerializer, tags=["auth"], summary="Tekshiruv savoli")
    def get(self, request):
        captcha_id, question = captcha.issue()
        return Response({"captcha_id": captcha_id, "question": question})


class CitizenLookupView(PublicView):
    @extend_schema(request=s.CitizenLookupSerializer, responses=s.CitizenSerializer, tags=["auth"],
                   summary="IIV dan F.I.Sh. ni olish")
    def post(self, request):
        data = s.CitizenLookupSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        person = citizen.lookup(**data.validated_data, ip=client_ip(request))
        # IIV javobida yashash manzili yo'q
        return Response({"name": person.full_name, "address": None})


class SmsSendView(PublicView):
    @extend_schema(request=s.SmsSendSerializer, responses=s.SmsSentSerializer, tags=["auth"],
                   summary="SMS kod yuborish")
    def post(self, request):
        data = s.SmsSendSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        captcha.require(v["captcha_id"], v["captcha_answer"])
        record = phone_codes.send_code(v["phone"], v["purpose"], ip=client_ip(request))
        return Response({
            "sms_session_id": record.id,
            "expires_in": int(phone_codes.CODE_TTL.total_seconds()),
            "retry_after": phone_codes.RESEND_AFTER,
        })


class RegisterView(PublicView):
    @extend_schema(request=s.RegisterSerializer, responses={201: s.AuthResultSerializer},
                   tags=["auth"], summary="Ro'yxatdan o'tish")
    def post(self, request):
        data = s.RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = accounts.register(**data.validated_data, ip=client_ip(request))
        return _auth_result(user, status.HTTP_201_CREATED)


class LoginView(PublicView):
    @extend_schema(request=s.LoginSerializer, responses=s.AuthResultSerializer, tags=["auth"],
                   summary="Kirish")
    def post(self, request):
        data = s.LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        captcha.require(v["captcha_id"], v["captcha_answer"])
        user = accounts.login(phone=v["phone"], password=v["password"], ip=client_ip(request))
        return _auth_result(user)


class RefreshView(TokenRefreshView):
    authentication_classes = []

    @extend_schema(tags=["auth"], summary="Tokenni yangilash")
    def post(self, request, *args, **kwargs):
        staff_auth.reject_admin_refresh(str(request.data.get("refresh") or ""))
        return super().post(request, *args, **kwargs)


class LogoutView(PublicView):
    @extend_schema(request=s.RefreshSerializer, responses={204: None}, tags=["auth"], summary="Chiqish")
    def post(self, request):
        data = s.RefreshSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            RefreshToken(data.validated_data["refresh"]).blacklist()
        except TokenError:
            pass  # allaqachon yaroqsiz — natija baribir "chiqildi"
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetView(PublicView):
    @extend_schema(request=s.PasswordResetSerializer, responses={204: None}, tags=["auth"],
                   summary="Parolni SMS kod bilan tiklash")
    def post(self, request):
        data = s.PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        accounts.reset_password(**data.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)
