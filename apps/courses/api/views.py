from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from ..models import CourseAccess, Mentor
from ..services.catalog import course_detail_queryset, published_courses
from . import serializers as s


class PublicMixin:
    # Katalog ochiq: muddati o'tgan token bilan kelgan so'rov ham 401 olmasin.
    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None


class CourseListView(PublicMixin, ListAPIView):
    serializer_class = s.CourseListSerializer

    def get_queryset(self):
        qs = published_courses()
        category = self.request.query_params.get("category")
        access = self.request.query_params.get("access")
        if category:
            qs = qs.filter(category=category)
        if access in CourseAccess.values:
            qs = qs.filter(access=access)
        return qs

    @extend_schema(
        tags=["courses"],
        summary="Kurslar katalogi",
        parameters=[
            OpenApiParameter("category", str, description="Yo'nalish bo'yicha filtr"),
            OpenApiParameter("access", str, enum=CourseAccess.values, description="group | open"),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class CourseDetailView(PublicMixin, RetrieveAPIView):
    serializer_class = s.CourseDetailSerializer
    lookup_url_kwarg = "course_id"

    def get_queryset(self):
        return course_detail_queryset()

    @extend_schema(tags=["courses"], summary="Kurs sahifasi (reja, talablar, sharhlar)")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class MentorListView(PublicMixin, ListAPIView):
    serializer_class = s.LandingMentorSerializer

    def get_queryset(self):
        return Mentor.objects.filter(show_on_landing=True).order_by("order", "name")

    @extend_schema(tags=["courses"], summary="Bosh sahifadagi mentorlar (admin belgilagan, tartib bo'yicha)")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
