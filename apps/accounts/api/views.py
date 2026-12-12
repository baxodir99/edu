from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.api.serializers import AuthResultSerializer
from apps.authentication.services.accounts import issue_tokens, revoke_all_tokens

from ..serializers import PasswordChangeSerializer, UserSerializer


class MeView(APIView):
    @extend_schema(responses=UserSerializer, tags=["me"], summary="Joriy foydalanuvchi")
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=UserSerializer, responses=UserSerializer, tags=["me"],
                   summary="Emailni o'zgartirish")
    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class PasswordChangeView(APIView):
    @extend_schema(request=PasswordChangeSerializer, responses=AuthResultSerializer, tags=["me"],
                   summary="Parolni o'zgartirish")
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        # Boshqa qurilmalardagi sessiyalar yopiladi; shu qurilma yangi token oladi
        revoke_all_tokens(user)
        return Response({"user": UserSerializer(user).data, **issue_tokens(user)})
