"""Sozlamalar (`settings`): o'quv qoidalari (standart qiymatlar) va integratsiyalar holati (faqat ko'rish).

Integratsiya kalitlari `.env` da — bu yerda hech qachon qiymati ko'rsatilmaydi, faqat "ulangan/ulanmagan".
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.common.exceptions import ApiError
from apps.siteconfig.services import config as service
from apps.staff.services import audit

from .common import StaffView, validated

TAG = ["admin: sozlamalar"]


def integrations():
    mock = settings.INTEGRATION_MODE == "mock"
    rows = [
        ("iiv", "IIV — shaxsiy ma'lumotlar (JShShIR, pasport)", bool(settings.IIV_URL)),
        ("sms", "SMS (kod, xabarlar)", bool(settings.SMS_URL)),
        ("billing", "Billing (birdarcha) — to'lovlar", bool(settings.BILLING_URL and settings.BILLING_LOGIN)),
        ("email", "Email (Brevo) — xodimlarga kirish kodi", bool(settings.BREVO_API_KEY)),
        ("zoom", "Zoom — jonli darslar (keyinroq; hozir havolani mentor qo'yadi)", False),
    ]
    return [{"key": key, "title": title, "connected": connected and not mock,
             "mode": "mock" if mock and key != "zoom" else ("real" if connected else "off")}
            for key, title, connected in rows]


def body(config):
    return {"learning": {name: getattr(config, name) for name in service.LEARNING_FIELDS},
            "certificate": {name: getattr(config, name) for name in service.CERTIFICATE_FIELDS},
            "updated_at": config.updated_at,
            "integrations": integrations(), "integration_mode": settings.INTEGRATION_MODE}


class SettingsInput(serializers.Serializer):
    video_min_watch_pct = serializers.IntegerField(min_value=1, max_value=100, required=False)
    quiz_pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False)
    exam_question_count = serializers.IntegerField(min_value=1, required=False)
    exam_time_limit_min = serializers.IntegerField(min_value=1, required=False)
    exam_attempts = serializers.IntegerField(min_value=1, required=False)
    exam_pass_score = serializers.IntegerField(min_value=1, max_value=100, required=False)
    live_link_before_min = serializers.IntegerField(min_value=0, max_value=1440, required=False)
    live_reminder_min = serializers.IntegerField(min_value=0, max_value=1440, required=False)
    task_late_hours = serializers.IntegerField(min_value=1, required=False)
    certificate_number_start = serializers.IntegerField(min_value=0, required=False)
    certificate_register_start = serializers.IntegerField(min_value=0, required=False)
    certificate_signer_title = serializers.CharField(max_length=100, required=False, allow_blank=True)
    certificate_signer_name = serializers.CharField(max_length=100, required=False, allow_blank=True)


class SettingsView(StaffView):
    resource = "settings"

    @extend_schema(tags=TAG, summary="Sozlamalar: o'quv qoidalari + integratsiyalar holati")
    def get(self, request):
        return Response(body(service.get()))

    @extend_schema(request=SettingsInput, tags=TAG,
                   summary="O'quv qoidalarini o'zgartirish (faqat YANGI video/test/bo'lim testiga ta'sir qiladi)")
    def patch(self, request):
        data = validated(SettingsInput, request.data)
        try:
            config = service.save(data)
        except ValidationError as error:   # pragma: no cover — serializer oldinroq ushlaydi
            raise ApiError("validation_error", "Qiymat noto'g'ri.", status_code=status.HTTP_400_BAD_REQUEST,
                           fields=error.message_dict) from None
        audit.record(request, "settings.update", "Sozlamalarni o'zgartirdi", None, values=data)
        return Response(body(config))
