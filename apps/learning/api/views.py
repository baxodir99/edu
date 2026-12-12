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
