"""Invoice: tasdiqlangan arizaga billing'da ochiladigan to'lov hujjati."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class InvoiceStatus(models.TextChoices):
    PENDING = "pending", "To'lov kutilmoqda"
    PAID = "paid", "To'langan"
    EXPIRED = "expired", "Muddati o'tdi"
    CANCELLED = "cancelled", "Bekor qilindi"


class Invoice(BaseModel):
    application = models.ForeignKey(
        "admissions.Application", verbose_name="ariza", on_delete=models.PROTECT, related_name="invoices"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="talaba", on_delete=models.PROTECT, related_name="invoices"
    )
    amount = models.PositiveIntegerField("summa (so'm)")
    status = models.CharField("holati", max_length=10, choices=InvoiceStatus.choices,
                              default=InvoiceStatus.PENDING)
    number = models.CharField("invoice raqami", max_length=32, unique=True, null=True, blank=True,
                              help_text="Billing bergan raqam. Bo'sh — billing'da hali ochilmagan (cron qayta urinadi).")
    billing_id = models.CharField("billing id", max_length=64, blank=True)
    pay_url = models.URLField("to'lov sahifasi", max_length=500, blank=True)
    expires_at = models.DateTimeField("amal qiladi")
    paid_at = models.DateTimeField("to'langan", null=True, blank=True)
    paid_source = models.CharField("to'lov manbai", max_length=30, blank=True)
    cancel_reason = models.CharField("bekor qilish sababi", max_length=255, blank=True)
    last_error = models.CharField("oxirgi xato", max_length=255, blank=True)
    needs_attention = models.BooleanField(
        "e'tibor kerak", default=False,
        help_text="Bekor qilingan/muddati o'tgan invoice to'langan yoki joy qolmagan: pulni qaytarish "
                  "yoki qo'lda yozish kerak.",
    )

    class Meta:
        verbose_name = "invoice"
        verbose_name_plural = "invoice'lar"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["application"], condition=Q(status="pending"),
                                    name="one_pending_invoice_per_application"),
        ]

    def __str__(self):
        return self.number or f"invoice {str(self.pk)[:8]}"
