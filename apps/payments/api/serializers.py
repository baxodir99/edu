from django.conf import settings
from rest_framework import serializers

from apps.integrations.base import is_mock

from ..models import Invoice, InvoiceStatus

# Frontenddagi PaymentStatus: 'paid' | 'due' (+ bizda muddati o'tgan / bekor qilingan)
STATUS_FOR_FRONT = {
    InvoiceStatus.PENDING: "due",
    InvoiceStatus.PAID: "paid",
    InvoiceStatus.EXPIRED: "expired",
    InvoiceStatus.CANCELLED: "cancelled",
}


class PaymentGroupSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    starts_on = serializers.DateField()


class PaymentSerializer(serializers.ModelSerializer):
    course_id = serializers.UUIDField(source="application.group.course_id")
    course = serializers.CharField(source="application.group.course.title")
    group = PaymentGroupSerializer(source="application.group")
    application_id = serializers.UUIDField(source="application.id")
    status = serializers.SerializerMethodField()
    date = serializers.SerializerMethodField()
    method = serializers.SerializerMethodField()
    pay_url = serializers.SerializerMethodField()
    note = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ("id", "number", "course_id", "course", "group", "application_id", "amount", "status",
                  "date", "expires_at", "paid_at", "method", "pay_url", "note")

    def get_status(self, obj) -> str:
        return STATUS_FOR_FRONT[obj.status]

    def get_date(self, obj) -> str:
        return (obj.paid_at or obj.created_at).date().isoformat()

    def get_method(self, obj) -> str | None:
        return "Onlayn to'lov (billing)" if obj.status == InvoiceStatus.PAID else None

    def get_pay_url(self, obj) -> str | None:
        if obj.status != InvoiceStatus.PENDING:
            return None
        # Mock (lokal) billing to'lov sahifasini bermaydi — frontend tugmasi uchun vaqtincha sayt manzili.
        return obj.pay_url or (settings.BILLING_MOCK_PAY_URL if is_mock() else None) or None

    def get_note(self, obj) -> str:
        if obj.status == InvoiceStatus.PENDING:
            if not obj.number:
                return "Invoice tayyorlanmoqda. Birozdan keyin qayta kiring."
            return f"Invoice № {obj.number}. {obj.expires_at:%d.%m.%Y} gacha to'lang."
        if obj.status == InvoiceStatus.PAID:
            return "To'langan." if not obj.needs_attention else "To'lov qabul qilindi, xodim siz bilan bog'lanadi."
        if obj.status == InvoiceStatus.EXPIRED:
            return "To'lov muddati o'tdi."
        return obj.cancel_reason or "Bekor qilindi."
