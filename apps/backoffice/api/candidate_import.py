"""Talabalarni Excel'dan guruhga biriktirish (`candidates`, 9e): shablon va yuklash.

Admin guruh yaratadi, keyin guruh sahifasida Excel yuklaydi. Talaba to'lovsiz, darhol o'qiydi; yangi talabaga
login va parol SMS/email bilan (`.env`). Mantiq — `admissions/services/importer.py`.
"""
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.admissions.services import importer
from apps.common.exceptions import ApiError
from apps.staff.services import audit

from .common import StaffView, validated
from .groups import XLSX, visible_group

TAG = ["admin: guruhlar"]


class CandidateImportInput(serializers.Serializer):
    file = serializers.FileField()


class CandidateTemplateView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Excel shablon: talabalarni guruhga yuklash", responses={(200, XLSX): bytes})
    def get(self, request, pk):
        visible_group(self, pk)
        response = HttpResponse(importer.template(), content_type=XLSX)
        response["Content-Disposition"] = 'attachment; filename="talabalar-shablon.xlsx"'
        return response


class CandidateImportView(StaffView):
    resource = "candidates"
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request={"multipart/form-data": CandidateImportInput},
                   parameters=[OpenApiParameter("dryRun", description="true — faqat tekshirish, saqlamaydi")],
                   tags=TAG, summary="Excel'dan talabalarni guruhga biriktirish (to'lovsiz; xato qator bo'lsa "
                                     "hech narsa saqlanmaydi)")
    def post(self, request, pk):
        group = visible_group(self, pk)
        upload = validated(CandidateImportInput, request.data)["file"]
        rows, errors = importer.parse(upload.read())
        result = importer.plan(group, rows) if rows else importer.Plan()
        errors = sorted(errors + result.errors, key=lambda e: e["row"] or 0)
        if errors:
            raise ApiError("validation_error", f"{len(errors)} ta qatorda xato — hech narsa saqlanmadi.",
                           status_code=status.HTTP_400_BAD_REQUEST, rows=errors, **result.summary())
        if request.query_params.get("dryRun") == "true":
            return Response({**result.summary(), "saved": False})
        created = importer.apply(group, result, request.user)
        notified = importer.notify(created, group)
        summary = result.summary()
        audit.record(request, "group.import_candidates",
                     f"Excel'dan {summary['new'] + summary['existing']} ta talabani guruhga biriktirdi: {group}",
                     group, **summary)
        return Response({**summary, "saved": True, "notified": notified}, status=status.HTTP_201_CREATED)
