import hmac

from django.conf import settings
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ApiError
from apps.common.utils import is_uuid
from apps.integrations.base import is_mock

from ..models import Invoice
from ..services import invoices
from . import serializers as s


def _mine(request):
    return Invoice.objects.filter(user=request.user).select_related("application__group__course")


class PaymentListView(APIView):
    @extend_schema(tags=["payments"], responses=s.PaymentSerializer(many=True), summary="To'lovlarim (invoice'lar)")
    def get(self, request):
        return Response(s.PaymentSerializer(_mine(request), many=True).data)


class PaymentDetailView(APIView):
    @extend_schema(tags=["payments"], responses=s.PaymentSerializer, summary="Bitta invoice")
    def get(self, request, invoice_id):
        if not is_uuid(invoice_id):
            raise ApiError("not_found", "Topilmadi.", status_code=status.HTTP_404_NOT_FOUND)
        return Response(s.PaymentSerializer(get_object_or_404(_mine(request), pk=invoice_id)).data)


class MockPayView(APIView):
    """Faqat lokal/test (mock + DEBUG): frontendchi to'lovni sinab ko'rishi uchun."""

    @extend_schema(tags=["payments"], request=None, responses=s.PaymentSerializer,
                   summary="[faqat mock] Invoice'ni to'langan qilish")
    def post(self, request, invoice_id):
        if not (is_mock() and settings.DEBUG) or not is_uuid(invoice_id):
            raise ApiError("not_found", "Topilmadi.", status_code=status.HTTP_404_NOT_FOUND)
        invoice = get_object_or_404(_mine(request), pk=invoice_id)
        invoices.mark_paid(invoice, "mock")
        invoice.refresh_from_db()
        return Response(s.PaymentSerializer(invoice).data)


class BillingWebhookView(APIView):
    """Billing callback'i: {"data": {"serial": <invoice>, "status": "paid", ...}}, Bearer token bilan."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=["payments"], exclude=True)
    def post(self, request):
        expected = settings.BILLING_WEBHOOK_TOKEN
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        if not expected or not hmac.compare_digest(token, expected):
            raise ApiError("permission_denied", "Token noto'g'ri.", status_code=status.HTTP_403_FORBIDDEN)
        data = request.data.get("data") or {}
        number, state = str(data.get("serial") or ""), str(data.get("status") or "").lower()
        invoice = Invoice.objects.filter(number=number).first() if number else None
        if invoice is None:
            raise ApiError("not_found", "Invoice topilmadi.", status_code=status.HTTP_404_NOT_FOUND)
        if state != "paid":
            return Response({"status": "ignored"})
        invoices.mark_paid(invoice, "billing_webhook")
        return Response({"status": "ok"})
