"""Texnik admin: sertifikatlar faqat ko'riladi (berish/bekor qilish — admin panel API, guruh sahifasida)."""
from django.contrib import admin, messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.decorators import action

from .models import Certificate
from .services import issuing


@admin.register(Certificate)
class CertificateAdmin(ModelAdmin):
    list_display = ("display_number", "full_name", "course_title", "group", "issued_on", "register_number",
                    "valid")
    list_filter = ("register_year", "course")
    search_fields = ("number", "last_name", "first_name", "pinfl", "code")
    readonly_fields = [f.name for f in Certificate._meta.fields] + ["pdf_link"]
    exclude = ("pdf",)
    actions = ["regenerate"]

    @admin.display(description="raqam", ordering="number")
    def display_number(self, obj):
        return obj.display_number

    @admin.display(description="haqiqiy", boolean=True)
    def valid(self, obj):
        return obj.is_valid

    @admin.display(description="PDF")
    def pdf_link(self, obj):
        if not obj.pdf:
            return "—"
        return format_html('<a href="{}" target="_blank">Ochish</a>',
                           reverse("admin:certificates_certificate_pdf", args=[obj.pk]))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("<uuid:pk>/pdf/", self.admin_site.admin_view(self.pdf_view),
                     name="certificates_certificate_pdf")] + super().get_urls()

    def pdf_view(self, request, pk):
        certificate = get_object_or_404(Certificate, pk=pk)
        if not certificate.pdf:
            raise Http404
        return FileResponse(certificate.pdf.open("rb"), filename=f"{certificate.display_number}.pdf",
                            content_type="application/pdf")

    @action(description="PDF ni qayta yaratish (Sozlamalar o'zgargan bo'lsa)")
    def regenerate(self, request, queryset):
        for certificate in queryset:
            issuing.render(certificate)
        messages.success(request, f"{queryset.count()} ta PDF qayta yaratildi.")
