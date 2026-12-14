from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid

from ..models import Application, CourseGroup
from ..services import applications
from . import serializers as s


class CourseGroupsView(ListAPIView):
    """Kursning saytda ko'rinadigan guruhlari (qabul ochiq bo'lmaganlari ham — sanasi ko'rinsin)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = s.GroupSerializer

    def get_queryset(self):
        if not is_uuid(self.kwargs["course_id"]):
            raise ApiError("not_found", "Kurs topilmadi.", status_code=status.HTTP_404_NOT_FOUND)
        return (
            CourseGroup.objects.filter(course_id=self.kwargs["course_id"], is_published=True,
                                       course__is_published=True)
            .select_related("course")
            .annotate(paid_total=Count("applications", filter=Q(applications__paid_at__isnull=False)))
            .order_by("starts_on")
        )

    @extend_schema(tags=["admissions"], summary="Kurs guruhlari (sanalar, o'rinlar, narx)")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


def _profile(user):
    citizen = getattr(user, "citizen", None)
    return {
        "pinfl": citizen.pinfl if citizen else "",
        "passport": f"{citizen.passport_series} {citizen.passport_number}" if citizen else "",
        "full_name": user.full_name,
        # Diplom va mehnat ma'lumoti hozircha so'ralmaydi (foydalanuvchi qarori, 2026-12-12).
        "documents": [],
    }


class ApplicantProfileView(APIView):
    @extend_schema(tags=["admissions"], responses=s.ApplicantProfileSerializer,
                   summary="Ariza formasi: IIV ma'lumotlari")
    def get(self, request):
        return Response(_profile(request.user))


class ApplicationsView(APIView):
    @extend_schema(tags=["admissions"], responses=s.ApplicationSerializer(many=True), summary="Arizalarim")
    def get(self, request):
        items = (Application.objects.filter(candidate=request.user)
                 .select_related("group__course").order_by("-created_at"))
        return Response(s.ApplicationSerializer(items, many=True).data)

    @extend_schema(tags=["admissions"], request={"multipart/form-data": s.ApplicationCreateSerializer,
                                                 "application/json": s.ApplicationCreateSerializer},
                   responses={201: s.ApplicationSerializer}, summary="Ariza topshirish")
    def post(self, request):
        data = s.ApplicationCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        application = applications.submit(request.user, data.validated_data["group_id"],
                                          data.validated_data.get("language_certificate"))
        return Response(s.ApplicationSerializer(application).data, status=status.HTTP_201_CREATED)


class ReinvoiceView(APIView):
    @extend_schema(tags=["admissions"], request=None, responses={201: s.ApplicationSerializer},
                   summary="Qayta to'lov olish (joy ochilganda)")
    def post(self, request, application_id):
        application = applications.reinvoice(request.user, application_id)
        return Response(s.ApplicationSerializer(application).data, status=status.HTTP_201_CREATED)
