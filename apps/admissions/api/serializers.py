import os

from rest_framework import serializers

from apps.common.validators import document_extension, max_file_size

from ..models import Application, CourseGroup
from ..services.applications import can_reinvoice, note_for


class GroupSerializer(serializers.ModelSerializer):
    course_id = serializers.UUIDField(source="course.id")
    price = serializers.IntegerField(source="course.price", help_text="Kurs narxi (so'm).")
    seats_left = serializers.SerializerMethodField()
    admission_open = serializers.SerializerMethodField()

    class Meta:
        model = CourseGroup
        fields = ("id", "course_id", "title", "starts_on", "ends_on", "capacity", "seats_left", "price",
                  "admission_opens_at", "admission_closes_at", "admission_open")

    def get_seats_left(self, obj) -> int:
        paid = getattr(obj, "paid_total", None)
        return max(obj.capacity - (obj.paid_count if paid is None else paid), 0)

    def get_admission_open(self, obj) -> bool:
        return obj.admission_open() and self.get_seats_left(obj) > 0


class ApplicantProfileSerializer(serializers.Serializer):
    pinfl = serializers.CharField()
    passport = serializers.CharField()
    full_name = serializers.CharField()
    documents = serializers.ListField(child=serializers.DictField(), help_text="Hozircha doim bo'sh.")


class ApplicationCreateSerializer(serializers.Serializer):
    group_id = serializers.UUIDField()
    language_certificate = serializers.FileField(required=False, allow_null=True,
                                                 validators=[document_extension, max_file_size])


class ApplicationGroupSerializer(serializers.ModelSerializer):
    price = serializers.IntegerField(source="course.price", help_text="Kurs narxi (so'm).")

    class Meta:
        model = CourseGroup
        fields = ("id", "title", "starts_on", "ends_on", "price")


class ApplicationSerializer(serializers.ModelSerializer):
    course_id = serializers.UUIDField(source="group.course_id")
    course = serializers.CharField(source="group.course.title")
    group = ApplicationGroupSerializer()
    submitted_at = serializers.DateTimeField(source="created_at", format="%Y-%m-%d")
    note = serializers.SerializerMethodField()
    language_certificate = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    can_reinvoice = serializers.SerializerMethodField(
        help_text="Guruhda joy ochildi: \"Qayta to'lov olish\" tugmasini ko'rsatish (POST .../reinvoice).")

    class Meta:
        model = Application
        fields = ("id", "course_id", "course", "group", "submitted_at", "status", "note",
                  "language_certificate", "paid", "can_reinvoice")

    def get_note(self, obj) -> str:
        return note_for(obj)

    def get_language_certificate(self, obj) -> str | None:
        return os.path.basename(obj.language_certificate.name) if obj.language_certificate else None

    def get_paid(self, obj) -> bool:
        return obj.paid_at is not None

    def get_can_reinvoice(self, obj) -> bool:
        return can_reinvoice(obj)
