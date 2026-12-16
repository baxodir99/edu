"""Sertifikatlar (`candidates`, 10a): guruh ro'yxatida qaror (beriladi / berilmaydi), tavsiya, reestr, PDF,
bekor qilish. Mantiq — `certificates/services/issuing.py`.

Ruxsat: ko'rish — `candidates.view` (mentor ham o'z guruhida ko'radi); qaror — `candidates.update` (faqat rol);
bekor qilish — `candidates.delete`.
"""
from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.certificates.models import Certificate
from apps.certificates.services import issuing
from apps.learning.models import Enrollment
from apps.staff.services import audit

from ..progress import snapshots, summary
from .common import StaffView, get_or_404, page, person, ref, sort, unprocessable, uuid_param, validated
from .groups import visible_group

TAG = ["admin: sertifikatlar"]


def certificate_body(certificate):
    return {
        "id": certificate.pk, "number": certificate.display_number, "register_number": certificate.register_number,
        "register_year": certificate.register_year, "code": certificate.code, "full_name": certificate.full_name,
        "candidate": person(certificate.user), "course": ref(certificate.course), "group": ref(certificate.group),
        "course_title": certificate.course_title, "hours": certificate.hours, "starts_on": certificate.starts_on,
        "ends_on": certificate.ends_on, "issued_on": certificate.issued_on, "valid": certificate.is_valid,
        "revoked_at": certificate.revoked_at, "revoked_reason": certificate.revoked_reason or None,
    }


def _rows(group):
    enrollments = list(Enrollment.objects.filter(group=group).select_related("user", "course", "group")
                       .prefetch_related("certificates").order_by("user__full_name"))
    snaps = snapshots(enrollments)
    rows = []
    for enrollment in enrollments:
        info = summary(snaps[enrollment.pk])
        recommended, reasons = issuing.recommendation(snaps[enrollment.pk])
        certificate = next((c for c in enrollment.certificates.all() if c.is_valid), None)
        rows.append({
            "enrollment_id": enrollment.pk, "candidate": person(enrollment.user), "status": enrollment.status,
            "progress": info["progress"], "lessons_done": info["lessons_done"],
            "lessons_total": info["lessons_total"], "exams_passed": info["exams_passed"],
            "exams_total": info["exams_total"], "final_exam": info["final_exam"],
            "recommended": recommended, "reasons": reasons,
            "decision": enrollment.certificate_decision or None, "decided_at": enrollment.decided_at,
            "decision_note": enrollment.decision_note or None,
            "certificate": certificate and certificate_body(certificate),
        })
    return rows


def group_certificates(group):
    rows = _rows(group)
    count = lambda key, value: sum(1 for row in rows if row[key] == value)   # noqa: E731
    return {
        "group_finished": timezone.localdate() > group.ends_on,
        "counts": {"total": len(rows), "recommended": count("recommended", True),
                   "issued": count("decision", "issued"), "denied": count("decision", "denied"),
                   "undecided": count("decision", None)},
        "items": rows,
    }


class DecisionInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=["issue", "deny", "clear"])
    enrollment_ids = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=1000)
    recommended = serializers.BooleanField(
        default=False, help_text="`issue` bilan: tavsiya qilingan va hali qaror qilinmaganlarning hammasiga.")
    issued_on = serializers.DateField(required=False, help_text="Sertifikatdagi sana (standart — bugun).")
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs.get("enrollment_ids") and not (attrs["action"] == "issue" and attrs["recommended"]):
            raise serializers.ValidationError({"enrollment_ids": ["Talabalarni tanlang."]})
        return attrs


class GroupCertificatesView(StaffView):
    resource = "candidates"
    actions = {"post": "update"}

    @extend_schema(tags=TAG, summary="Guruh: sertifikat qarorlari, tavsiya va sabablar")
    def get(self, request, pk):
        return Response(group_certificates(visible_group(self, pk)))

    @extend_schema(request=DecisionInput, tags=TAG,
                   summary="Qaror: beriladi (sertifikat yaratiladi) / berilmaydi / qarorni olib tashlash")
    def post(self, request, pk):
        group = visible_group(self, pk)
        data = validated(DecisionInput, request.data)
        enrollments = Enrollment.objects.filter(group=group).select_related("user__citizen", "course", "group")
        if data.get("enrollment_ids"):
            enrollments = enrollments.filter(pk__in=data["enrollment_ids"])
            missing = set(data["enrollment_ids"]) - {e.pk for e in enrollments}
            if missing:
                raise unprocessable("not_in_group", "Tanlanganlarning bir qismi bu guruhda emas.",
                                    enrollment_ids=sorted(str(pk) for pk in missing))
        else:
            enrollments = enrollments.filter(certificate_decision="")
            snaps = snapshots(list(enrollments))
            enrollments = [e for e in enrollments if issuing.recommendation(snaps[e.pk])[0]]
        done, skipped = 0, []
        for enrollment in enrollments:
            if data["action"] == "issue":
                _, problem = issuing.issue(enrollment, request.user, data.get("issued_on"))
            elif data["action"] == "deny":
                problem = issuing.deny(enrollment, request.user, data.get("note", ""))
            else:
                problem = issuing.clear(enrollment, request.user)
            if problem:
                skipped.append({"enrollment_id": enrollment.pk, "candidate": person(enrollment.user),
                                "reason": problem})
            else:
                done += 1
        chat_closed = issuing.close_chat_if_done(group, request.user)
        if done:
            audit.record(request, f"certificate.{data['action']}",
                         f"Sertifikat qarori ({data['action']}): {done} ta talaba — {group}", group, count=done)
        return Response({"done": done, "skipped": skipped, "chat_closed": chat_closed,
                         **group_certificates(group)})


def _registry(view, request):
    qs = view.scoped(Certificate.objects.select_related("user", "course", "group"), "group")
    params = request.query_params
    if (course := uuid_param(request, "courseId")):
        qs = qs.filter(course_id=course)
    if (group := uuid_param(request, "groupId")):
        qs = qs.filter(group_id=group)
    if (params.get("year") or "").isdigit():
        qs = qs.filter(register_year=int(params["year"]))
    if params.get("valid") in ("true", "false"):
        qs = qs.filter(revoked_at__isnull=params["valid"] == "true")
    if (q := (params.get("q") or "").strip()):
        digits = "".join(ch for ch in q if ch.isdigit())
        match = Q(last_name__icontains=q) | Q(first_name__icontains=q) | Q(user__phone__contains=q)
        if digits:
            match |= Q(number=int(digits)) | Q(pinfl=digits)
        qs = qs.filter(match)
    return sort(request, qs, {"number": "number", "issuedOn": "issued_on"}, ("-number",))


class CertificateListView(StaffView):
    resource = "candidates"

    @extend_schema(parameters=[OpenApiParameter("q", description="raqam, F.I.Sh., telefon, JShShIR"),
                               OpenApiParameter("courseId"), OpenApiParameter("groupId"),
                               OpenApiParameter("year", int, description="qayd yili"),
                               OpenApiParameter("valid", description="true | false (bekor qilinganlar)"),
                               OpenApiParameter("sort", description="number, issuedOn"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Sertifikatlar reestri", operation_id="admin_certificates_list")
    def get(self, request):
        return page(request, _registry(self, request), lambda rows: [certificate_body(c) for c in rows])


def _certificate(view, pk):
    qs = view.scoped(Certificate.objects.select_related("user", "course", "group", "enrollment"), "group")
    return get_or_404(qs, pk, "Sertifikat topilmadi.")


class CertificateDetailView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="Sertifikat")
    def get(self, request, pk):
        return Response(certificate_body(_certificate(self, pk)))


class CertificatePdfView(StaffView):
    resource = "candidates"

    @extend_schema(tags=TAG, summary="PDF", responses={(200, "application/pdf"): bytes})
    def get(self, request, pk):
        certificate = _certificate(self, pk)
        if not certificate.pdf:
            issuing.render(certificate)
        return FileResponse(certificate.pdf.open("rb"), filename=f"{certificate.display_number}.pdf",
                            content_type="application/pdf")


class RevokeInput(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


class CertificateRevokeView(StaffView):
    resource = "candidates"
    actions = {"post": "delete"}

    @extend_schema(request=RevokeInput, tags=TAG,
                   summary="Bekor qilish (raqam band qoladi; qaror bo'shatiladi — qayta berish mumkin)")
    def post(self, request, pk):
        certificate = _certificate(self, pk)
        reason = validated(RevokeInput, request.data)["reason"]
        if not issuing.revoke(certificate, request.user, reason):
            raise unprocessable("already_revoked", "Sertifikat allaqachon bekor qilingan.")
        audit.record(request, "certificate.revoke", f"Sertifikatni bekor qildi: {certificate} — {reason}",
                     certificate, reason=reason)
        return Response(certificate_body(certificate))
