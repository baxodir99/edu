"""Talaba: "Sertifikatlarim" va PDF. Ochiq: QR orqali tekshirish (kod tasodifiy 32 belgi — taxmin qilinmaydi).

Yagona tekshirish sahifasi (verification) keyin qilinadi — o'shanda ham shu ochiq API ishlatiladi.
"""
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid

from ..models import Certificate
from ..services import issuing

TAG = ["sertifikatlar"]


def body(certificate):
    return {
        "id": certificate.pk, "number": certificate.display_number, "register_number": certificate.register_number,
        "full_name": certificate.full_name, "course_id": certificate.course_id,
        "course_title": certificate.course_title, "group": {"id": certificate.group_id,
                                                           "title": certificate.group.title},
        "hours": certificate.hours, "starts_on": certificate.starts_on, "ends_on": certificate.ends_on,
        "issued_on": certificate.issued_on, "valid": certificate.is_valid, "verify_code": certificate.code,
    }


def _not_found():
    return ApiError("not_found", "Sertifikat topilmadi.", status_code=404)


def _pdf(certificate):
    if not certificate.pdf:
        issuing.render(certificate)
    return FileResponse(certificate.pdf.open("rb"), filename=f"{certificate.display_number}.pdf",
                        content_type="application/pdf")


class MyCertificatesView(APIView):
    @extend_schema(tags=TAG, summary="Sertifikatlarim (bekor qilinganlar ham — `valid: false`)",
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rows = Certificate.objects.filter(user=request.user).select_related("group").order_by("-issued_on")
        return Response({"items": [body(c) for c in rows]})


class MyCertificatePdfView(APIView):
    @extend_schema(tags=TAG, summary="Sertifikat PDF", responses={(200, "application/pdf"): bytes})
    def get(self, request, pk):
        certificate = Certificate.objects.filter(user=request.user, pk=pk).first() if is_uuid(pk) else None
        if certificate is None:
            raise _not_found()
        return _pdf(certificate)


def _by_code(code):
    certificate = (Certificate.objects.filter(code=code).select_related("group").first()
                   if len(code) == 32 else None)
    if certificate is None:
        raise _not_found()
    return certificate


class VerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=TAG, summary="Ochiq tekshirish (QR): haqiqiymi yoki bekor qilinganmi",
                   responses=OpenApiTypes.OBJECT)
    def get(self, request, code):
        certificate = _by_code(code)
        data = body(certificate)
        data.pop("verify_code")
        data.pop("id")
        data["revoked_at"] = certificate.revoked_at
        return Response(data)


class VerifyPdfView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=TAG, summary="Ochiq tekshirish: PDF", responses={(200, "application/pdf"): bytes})
    def get(self, request, code):
        certificate = _by_code(code)
        if not certificate.is_valid:
            raise ApiError("certificate_revoked", "Sertifikat bekor qilingan.", status_code=410)
        return _pdf(certificate)
