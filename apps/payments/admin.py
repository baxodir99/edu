"""Invoice'lar: holat, billing'dan tekshirish, qo'lda to'langan deb belgilash."""
from django.contrib import admin, messages
from unfold.admin import ModelAdmin
from unfold.decorators import action

from apps.integrations.base import IntegrationError
from apps.integrations import billing

from .models import Invoice, InvoiceStatus
from .services import invoices as service


@admin.register(Invoice)
class InvoiceAdmin(ModelAdmin):
    list_display = ("number_or_dash", "candidate", "group", "amount", "status", "expires_at", "paid_at",
                    "needs_attention")
    list_filter = ("status", "needs_attention", "application__group__course", "application__group")
    search_fields = ("number", "user__full_name", "user__phone", "user__citizen__pinfl")
    list_select_related = ("user", "application__group")
    readonly_fields = [f.name for f in Invoice._meta.fields if f.name not in ("id", "needs_attention")]
    fields = ("application", "user", "amount", "status", "number", "billing_id", "pay_url", "expires_at",
              "paid_at", "paid_source", "cancel_reason", "last_error", "needs_attention", "created_at")
    actions = ["check_in_billing", "open_in_billing", "mark_paid_manually"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="invoice", ordering="number")
    def number_or_dash(self, obj):
        return obj.number or "— (billing'da ochilmagan)"

    @admin.display(description="nomzod", ordering="user__full_name")
    def candidate(self, obj):
        return obj.user.full_name

    @admin.display(description="guruh")
    def group(self, obj):
        return obj.application.group

    @action(description="Billing'dan tekshirish")
    def check_in_billing(self, request, queryset):
        paid = unpaid = errors = 0
        for invoice in queryset.filter(number__isnull=False).exclude(status=InvoiceStatus.PAID):
            try:
                if billing.is_paid(invoice.number):
                    service.mark_paid(invoice, "admin_check")
                    paid += 1
                else:
                    unpaid += 1
            except IntegrationError:
                errors += 1
        self.message_user(request, f"To'landi: {paid}, hali to'lanmagan: {unpaid}, xato: {errors}.",
                          messages.WARNING if errors else messages.SUCCESS)

    @action(description="Billing'da qayta ochish (raqami yo'qlarini)")
    def open_in_billing(self, request, queryset):
        opened = sum(1 for inv in queryset.filter(number__isnull=True, status=InvoiceStatus.PENDING)
                     if service.open_in_billing(inv).number)
        self.message_user(request, f"Ochildi: {opened}.")

    @action(description="To'langan deb belgilash (qo'lda — kvitansiya tekshirilgandan keyin)")
    def mark_paid_manually(self, request, queryset):
        done = sum(1 for inv in queryset.exclude(status=InvoiceStatus.PAID)
                   if service.mark_paid(inv, f"admin:{request.user.phone}"))
        self.message_user(request, f"To'langan deb belgilandi: {done}.")
