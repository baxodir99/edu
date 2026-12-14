from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..services.enrollments import enroll_open

EnrollResult = inline_serializer("EnrollResult", {
    "course_id": serializers.UUIDField(), "status": serializers.CharField(),
})


class EnrollView(APIView):
    @extend_schema(tags=["learning"], request=None, responses={200: EnrollResult, 201: EnrollResult},
                   summary="Tekin kursga yozilish")
    def post(self, request, course_id):
        enrollment, created = enroll_open(request.user, course_id)
        return Response({"course_id": enrollment.course_id, "status": enrollment.status},
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


# ---------------------------------------------------------------- 7a: o'qish zanjiri

from ..models import Enrollment  # noqa: E402
from ..services import progress as service  # noqa: E402
from . import serializers as s  # noqa: E402

ENROLLMENT_FIELDS = {
    "course_id": serializers.UUIDField(), "course": serializers.CharField(),
    "status": serializers.ChoiceField(["active", "completed", "suspended"]),
    "started": serializers.BooleanField(help_text="Guruh boshlanganmi (tekin kursda doim true)."),
    "group": serializers.DictField(allow_null=True, help_text="{id, title, startsOn, endsOn, mentors[]}"),
    "progress": serializers.IntegerField(help_text="Bajarilgan darslar, %."),
    "next_lesson_id": serializers.UUIDField(allow_null=True),
    "lessons": serializers.ListField(child=serializers.DictField()),
    "exams": serializers.ListField(child=serializers.DictField()),
}
EnrollmentBody = inline_serializer("Enrollment", ENROLLMENT_FIELDS)
EnrollmentList = inline_serializer("EnrollmentList", ENROLLMENT_FIELDS, many=True)
MaterialBody = inline_serializer("LessonMaterial", {
    "lesson_id": serializers.UUIDField(), "type": serializers.CharField(), "title": serializers.CharField(),
    "status": serializers.CharField(), "content": serializers.DictField(allow_null=True),
})


class EnrollmentsView(APIView):
    @extend_schema(tags=["learning"], responses=EnrollmentList, summary="Kurslarim")
    def get(self, request):
        latest = {}
        for enrollment in (Enrollment.objects.filter(user=request.user).select_related("course", "group")
                           .order_by("created_at")):
            latest[enrollment.course_id] = enrollment       # kursga oxirgi o'qish
        bodies = [s.enrollment_body(service.recompute(e)) for e in latest.values()]
        return Response(sorted(bodies, key=lambda body: body["course"]))


class EnrollmentView(APIView):
    @extend_schema(tags=["learning"], responses=EnrollmentBody, summary="Kursdagi o'qishim (darslar holati)")
    def get(self, request, course_id):
        enrollment = service.find_enrollment(request.user, course_id)
        return Response(s.enrollment_body(service.recompute(enrollment)))


class ProgressView(APIView):
    @extend_schema(tags=["learning"], request=s.ProgressInput, responses=EnrollmentBody,
                   summary="Progress: video (watchedSeconds), PDF (pagesViewed), slaydlar (slidesViewed)")
    def patch(self, request, course_id, lesson_id):
        data = s.ProgressInput(data=request.data)
        data.is_valid(raise_exception=True)
        enrollment = service.find_enrollment(request.user, course_id)
        values = {key: data.validated_data.get(key) for key in ("watched_seconds", "pages_viewed", "slides_viewed")}
        return Response(s.enrollment_body(service.save_progress(enrollment, lesson_id, **values)))


class CompleteView(APIView):
    @extend_schema(tags=["learning"], request=None, responses=EnrollmentBody,
                   summary="\"O'qib chiqdim\" (matn darsi)")
    def post(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        return Response(s.enrollment_body(service.complete(enrollment, lesson_id)))


class MaterialView(APIView):
    @extend_schema(tags=["learning"], responses=MaterialBody, summary="Dars materiali")
    def get(self, request, course_id, lesson_id):
        enrollment = service.find_enrollment(request.user, course_id)
        snap, row = service.material_row(enrollment, lesson_id)
        return Response(s.material_body(request, snap, row))
