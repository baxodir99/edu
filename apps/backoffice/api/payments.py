"""To'lovlar (`payments`): invoice'lar ro'yxati, oy bo'yicha hisobot, Excel, billing'dan tekshirish, qo'lda belgilash.

To'lov — billing (birdarcha) orqali (foydalanuvchi qarori). Dizayndagi Click/Payme, karta, "qaytarish" — yo'q:
pul qaytarilishi billing/buxgalteriyada; bizda `needsAttention` (bekor qilingan invoice to'langan yoki joy
qolmagan) — admin hal qilib, izoh bilan belgilaydi.
"""
import io
from datetime import date, datetime

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.common.exceptions import ApiError
from apps.integrations import billing
from apps.integrations.base import IntegrationError
from apps.payments.models import Invoice, InvoiceStatus
from apps.payments.services import invoices as service
from apps.staff.services import audit

from .common import StaffView, get_or_404, page, person, ref, sort, unprocessable, uuid_param, validated

TAG = ["admin: to'lovlar"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _month(value):
    """`2026-12` → (oy boshi, keyingi oy boshi) yoki None."""
    try:
        first = datetime.strptime(value or "", "%Y-%m").date()
    except ValueError:
        return None
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(first, datetime.min.time()), tz),
            timezone.make_aware(datetime.combine(nxt, datetime.min.time()), tz))


def invoice_body(invoice):
    group = invoice.application.group
    return {
        "id": invoice.pk, "number": invoice.number, "candidate": person(invoice.user), "course": ref(group.course),
        "group": ref(group), "application_id": invoice.application_id, "amount": invoice.amount,
        "status": invoice.status, "created_at": invoice.created_at, "expires_at": invoice.expires_at,
        "paid_at": invoice.paid_at, "paid_source": invoice.paid_source or None,
        "needs_attention": invoice.needs_attention, "cancel_reason": invoice.cancel_reason or None,
        "last_error": invoice.last_error or None, "pay_url": invoice.pay_url or None,
    }


def _filtered(request):
    qs = Invoice.objects.select_related("user", "application__group__course")
    params = request.query_params
    if (period := _month(params.get("month"))):
        start, end = period
        qs = qs.filter(Q(created_at__gte=start, created_at__lt=end) | Q(paid_at__gte=start, paid_at__lt=end))
    if (course := uuid_param(request, "courseId")):
        qs = qs.filter(application__group__course_id=course)
    if (group := uuid_param(request, "groupId")):
        qs = qs.filter(application__group_id=group)
    if (q := (params.get("q") or "").strip()):
        qs = qs.filter(Q(number__icontains=q) | Q(user__full_name__icontains=q) | Q(user__phone__contains=q)
                       | Q(user__citizen__pinfl=q))
    counts = {s: qs.filter(status=s).count() for s in InvoiceStatus.values}
    counts["needs_attention"] = qs.filter(needs_attention=True).count()
    if params.get("status") in InvoiceStatus.values:
        qs = qs.filter(status=params["status"])
    if params.get("needsAttention") == "true":
        qs = qs.filter(needs_attention=True)
    qs = sort(request, qs, {"createdAt": "created_at", "paidAt": "paid_at", "amount": "amount"}, ("-created_at",))
    return qs, counts


FILTERS = [OpenApiParameter("month", description="YYYY-MM — shu oyda yaratilgan yoki to'langan"),
           OpenApiParameter("status", description="pending | paid | expired | cancelled"),
           OpenApiParameter("needsAttention", description="true"), OpenApiParameter("courseId"),
           OpenApiParameter("groupId"), OpenApiParameter("q", description="invoice raqami, ism, telefon, JShShIR"),
           OpenApiParameter("sort", description="createdAt, paidAt, amount")]


class PaymentListView(StaffView):
    resource = "payments"

    @extend_schema(parameters=[*FILTERS, OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Invoice'lar (`counts`: holatlar + needsAttention)",
                   operation_id="admin_payments_list")
    def get(self, request):
        qs, counts = _filtered(request)
        response = page(request, qs, lambda rows: [invoice_body(i) for i in rows])
        response.data["counts"] = counts
        response.data["page_total"] = sum(i["amount"] for i in response.data["items"])
        return response


class PaymentSummaryView(StaffView):
    resource = "payments"

    @extend_schema(parameters=[OpenApiParameter("month", description="YYYY-MM (standart — joriy oy)")], tags=TAG,
                   summary="Oy hisoboti: to'langan, kutilmoqda, bekor/muddati o'tgan, e'tibor kerak, kurslar bo'yicha")
    def get(self, request):
        start, end = (_month(request.query_params.get("month"))
                      or _month(f"{timezone.localdate():%Y-%m}"))
        paid = Invoice.objects.filter(status=InvoiceStatus.PAID, paid_at__gte=start, paid_at__lt=end)
        pending = Invoice.objects.filter(status=InvoiceStatus.PENDING)
        closed = Invoice.objects.filter(status__in=[InvoiceStatus.EXPIRED, InvoiceStatus.CANCELLED],
                                        updated_at__gte=start, updated_at__lt=end)
        by_course = (paid.values("application__group__course", "application__group__course__title")
                     .annotate(total=Sum("amount"), count=Count("pk")).order_by("-total"))
        return Response({
            "month": f"{start:%Y-%m}",
            "paid": {"total": paid.aggregate(s=Sum("amount"))["s"] or 0, "count": paid.count()},
            "pending": {"total": pending.aggregate(s=Sum("amount"))["s"] or 0, "count": pending.count()},
            "closed": {"count": closed.count()},
            "needs_attention": Invoice.objects.filter(needs_attention=True).count(),
            "by_course": [{"course": {"id": row["application__group__course"],
                                      "title": row["application__group__course__title"]},
                           "total": row["total"], "count": row["count"]} for row in by_course],
        })


class PaymentExportView(StaffView):
    resource = "payments"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Excel hisobot (filtrlar bilan)",
                   responses={(200, XLSX): bytes})
    def get(self, request):
        from openpyxl import Workbook
        from openpyxl.styles import Font

        qs, _ = _filtered(request)
        book = Workbook()
        sheet = book.active
        sheet.title = "To'lovlar"
        sheet.append(["Invoice", "Talaba", "Telefon", "Kurs", "Guruh", "Summa", "Holati", "Yaratilgan",
                      "To'langan", "E'tibor kerak"])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        local = lambda value: timezone.localtime(value).replace(tzinfo=None) if value else None   # noqa: E731
        total = 0
        for invoice in qs[:20000]:
            group = invoice.application.group
            sheet.append([invoice.number or "", invoice.user.full_name, invoice.user.phone, group.course.title,
                          group.title, invoice.amount, invoice.get_status_display(), local(invoice.created_at),
                          local(invoice.paid_at), "ha" if invoice.needs_attention else ""])
            total += invoice.amount if invoice.status == InvoiceStatus.PAID else 0
        sheet.append([])
        sheet.append(["Jami to'langan", "", "", "", "", total])
        buffer = io.BytesIO()
        book.save(buffer)
        audit.record(request, "payment.export", "To'lovlar hisobotini yuklab oldi")
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response["Content-Disposition"] = 'attachment; filename="tolovlar.xlsx"'
        return response


def _invoice(pk):
    return get_or_404(Invoice.objects.select_related("user", "application__group__course"), pk,
                      "Invoice topilmadi.")


class PaymentCommentInput(serializers.Serializer):
    comment = serializers.CharField(max_length=500)


class PaymentDetailView(StaffView):
    resource = "payments"

    @extend_schema(tags=TAG, summary="Invoice")
    def get(self, request, pk):
        return Response(invoice_body(_invoice(pk)))


class PaymentCheckView(StaffView):
    resource = "payments"
    actions = {"post": "update"}

    @extend_schema(request=None, tags=TAG, summary="Billing'dan tekshirish (raqami yo'q bo'lsa — billing'da ochish)")
    def post(self, request, pk):
        invoice = _invoice(pk)
        if invoice.status == InvoiceStatus.PAID:
            return Response(invoice_body(invoice))
        if not invoice.number:
            if invoice.status == InvoiceStatus.PENDING:
                service.open_in_billing(invoice)
            return Response(invoice_body(_invoice(pk)))
        try:
            if billing.is_paid(invoice.number):
                service.mark_paid(invoice, "admin_check")
                audit.record(request, "payment.paid", f"Billing'da to'langan: {invoice.number}", invoice)
        except IntegrationError:
            raise ApiError("service_unavailable", "Billing javob bermadi. Keyinroq urinib ko'ring.",
                           status_code=503) from None
        return Response(invoice_body(_invoice(pk)))


class PaymentMarkPaidView(StaffView):
    resource = "payments"
    actions = {"post": "update"}

    @extend_schema(request=PaymentCommentInput, tags=TAG,
                   summary="Qo'lda to'langan (kvitansiya tekshirilgach; izoh majburiy)",
                   description="Bekor qilingan/muddati o'tgan yoki joy qolmagan bo'lsa — `needsAttention`, "
                               "o'qishga yozilmaydi.")
    def post(self, request, pk):
        invoice = _invoice(pk)
        comment = validated(PaymentCommentInput, request.data)["comment"]
        if invoice.status == InvoiceStatus.PAID:
            raise unprocessable("already_paid", "Invoice allaqachon to'langan.")
        service.mark_paid(invoice, f"admin:{request.user.phone}")
        audit.record(request, "payment.mark_paid", f"Qo'lda to'langan deb belgiladi: {invoice.number or invoice.pk}"
                                                   f" — {comment}", invoice, comment=comment)
        return Response(invoice_body(_invoice(pk)))


class PaymentResolveView(StaffView):
    resource = "payments"
    actions = {"post": "update"}

    @extend_schema(request=PaymentCommentInput, tags=TAG,
                   summary="\"E'tibor kerak\" hal qilindi (pul qaytarildi yoki qo'lda yozildi — izoh bilan)")
    def post(self, request, pk):
        invoice = _invoice(pk)
        comment = validated(PaymentCommentInput, request.data)["comment"]
        if not invoice.needs_attention:
            raise unprocessable("not_allowed", "Bu invoice'da hal qilinadigan muammo yo'q.")
        invoice.needs_attention = False
        invoice.save(update_fields=["needs_attention", "updated_at"])
        audit.record(request, "payment.resolve", f"Muammoni hal qildi: {invoice.number or invoice.pk} — {comment}",
                     invoice, comment=comment)
        return Response(invoice_body(invoice))
