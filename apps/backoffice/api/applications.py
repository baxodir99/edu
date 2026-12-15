"""Arizalar: ro'yxat, ko'rish, til sertifikati, tasdiqlash / rad etish.

Guruh bo'yicha cheklanmaydi — "arizalar" ruxsatining o'zi yetarli (`staff.services.access`).
Tasdiqlash → invoice (`admissions.services.applications.approve`), xuddi Unfold'dagidek.
"""
import mimetypes
import os

import re

from django.db.models import Count, Prefetch, Q
from django.http import FileResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.admissions.models import Application
from apps.admissions.services import applications as service
from apps.payments.models import Invoice
from apps.staff.services import audit

from .common import StaffView, get_or_404, not_found, page, person, sort, unprocessable, uuid_param, validated

TAG = ["admin: arizalar"]
FILTERS = [
    OpenApiParameter("status", description="pending | approved | rejected"),
    OpenApiParameter("groupId"), OpenApiParameter("courseId"),
    OpenApiParameter("paid", description="true | false"),
    OpenApiParameter("q", description="F.I.Sh., telefon, JShShIR yoki ariza raqamining boshi (shortId)"),
    OpenApiParameter("sort", description="createdAt | reviewedAt | paidAt, oldida '-' — kamayish"),
    OpenApiParameter("page", int), OpenApiParameter("limit", int),
]


def _invoice(invoice):
    if invoice is None:
        return None
    return {"id": invoice.pk, "number": invoice.number, "amount": invoice.amount, "status": invoice.status,
            "expires_at": invoice.expires_at, "paid_at": invoice.paid_at,
            "needs_attention": invoice.needs_attention}


def short_id(pk):
    """Ro'yxatda ko'rsatish uchun: UUID ning birinchi 8 belgisi (ariza raqami — to'liq UUID)."""
    return str(pk)[:8]


SHORT_ID = re.compile(r"^[0-9a-fA-F]{4,8}$")


def application_body(app, detail=False):
    invoices = list(app.invoices.all())          # prefetch — eng yangisi birinchi
    citizen = getattr(app.candidate, "citizen", None)
    body = {
        "id": app.pk, "short_id": short_id(app.pk), "status": app.status,
        "candidate": {**person(app.candidate), "pinfl": citizen.pinfl if citizen else None},
        "group": {"id": app.group_id, "title": app.group.title},
        "course": {"id": app.group.course_id, "title": app.group.course.title},
        "created_at": app.created_at, "reviewed_at": app.reviewed_at,
        "reviewed_by": person(app.reviewed_by), "reject_reason": app.reject_reason,
        "closed_reason": app.closed_reason or None, "paid_at": app.paid_at,
        "has_certificate": bool(app.language_certificate),
        "invoice": _invoice(invoices[0] if invoices else None),
    }
    if detail:
        body["invoices"] = [_invoice(invoice) for invoice in invoices]
        body["citizen"] = citizen and {
            "last_name": citizen.last_name, "first_name": citizen.first_name, "middle_name": citizen.middle_name,
            "birth_date": citizen.birth_date, "passport": citizen.passport, "pinfl": citizen.pinfl,
        }
        body["candidate"]["email"] = app.candidate.email
    return body


def _queryset():
    return (Application.objects
            .select_related("candidate__citizen", "group__course", "reviewed_by")
            .prefetch_related(Prefetch("invoices", queryset=Invoice.objects.order_by("-created_at"))))


class ApplicationListView(StaffView):
    resource = "applications"

    @extend_schema(parameters=FILTERS, tags=TAG, summary="Arizalar", operation_id="admin_applications_list")
    def get(self, request):
        qs = _queryset()
        params = request.query_params
        if (group := uuid_param(request, "groupId")):
            qs = qs.filter(group_id=group)
        if (course := uuid_param(request, "courseId")):
            qs = qs.filter(group__course_id=course)
        if params.get("paid") in ("true", "false"):
            qs = qs.filter(paid_at__isnull=params["paid"] == "false")
        if (q := (params.get("q") or "").strip()):
            match = (Q(candidate__full_name__icontains=q) | Q(candidate__phone__contains=q)
                     | Q(candidate__citizen__pinfl=q))
            if SHORT_ID.match(q):
                match |= Q(id__startswith=q.lower())
            qs = qs.filter(match)
        # tablar ustidagi sonlar — holat filtridan oldin
        counts = dict(qs.order_by().values("status").annotate(n=Count("pk")).values_list("status", "n"))
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        qs = sort(request, qs, {"createdAt": "created_at", "reviewedAt": "reviewed_at", "paidAt": "paid_at"},
                  ("-created_at",))
        response = page(request, qs, lambda rows: [application_body(app) for app in rows])
        response.data["counts"] = {status: counts.get(status, 0) for status in ("pending", "approved", "rejected")}
        return response


class ApplicationDetailView(StaffView):
    resource = "applications"

    @extend_schema(tags=TAG, summary="Ariza")
    def get(self, request, pk):
        return Response(application_body(get_or_404(_queryset(), pk, "Ariza topilmadi."), detail=True))


class CertificateView(StaffView):
    resource = "applications"

    @extend_schema(tags=TAG, summary="Til sertifikati fayli", responses={(200, "application/octet-stream"): bytes})
    def get(self, request, pk):
        app = get_or_404(Application.objects.all(), pk, "Ariza topilmadi.")
        file = app.language_certificate
        if not file:
            raise not_found("Sertifikat yuklanmagan.")
        name = os.path.basename(file.name)
        return FileResponse(file.open("rb"), filename=name,
                            content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")


class RejectInput(serializers.Serializer):
    reason = serializers.CharField(max_length=2000, help_text="Talabaga ko'rsatiladi.")


def _decide(request, pk, decide, action, summary):
    app = get_or_404(_queryset(), pk, "Ariza topilmadi.")
    try:
        decide(app)
    except ValueError as exc:
        raise unprocessable("application_not_allowed", str(exc)) from None
    audit.record(request, action, f"{summary}: {app.candidate.full_name} — {app.group.title}", app)
    return Response(application_body(_queryset().get(pk=app.pk), detail=True))


class ApproveView(StaffView):
    resource = "applications"
    actions = {"post": "update"}

    @extend_schema(request=None, tags=TAG, summary="Tasdiqlash → invoice ochiladi")
    def post(self, request, pk):
        return _decide(request, pk, lambda app: service.approve(app, request.user),
                       "application.approve", "Arizani tasdiqladi")


class RejectView(StaffView):
    resource = "applications"
    actions = {"post": "update"}

    @extend_schema(request=RejectInput, tags=TAG, summary="Rad etish (sabab talabaga ko'rinadi)")
    def post(self, request, pk):
        reason = validated(RejectInput, request.data)["reason"]
        return _decide(request, pk, lambda app: service.reject(app, request.user, reason),
                       "application.reject", "Arizani rad etdi")
