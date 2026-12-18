from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ..models import Course, Lesson, Mentor, Module, Requirement, Review, lines, paragraphs
from ..services.catalog import format_minutes


def media_url(request, field, fallback=""):
    """Yuklangan fayl bo'lsa uning to'liq manzili, bo'lmasa tashqi havola (yoki bo'sh)."""
    if field:
        return request.build_absolute_uri(field.url) if request else field.url
    return fallback or None


class MentorSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="position")
    photo = serializers.SerializerMethodField()

    class Meta:
        model = Mentor
        fields = ("name", "role", "bio", "photo")

    def get_photo(self, obj) -> str | None:
        return media_url(self.context.get("request"), obj.photo)


class LandingMentorSerializer(MentorSerializer):
    """Bosh sahifadagi "Professional mentorlar" bloki (`newD` `pages/landing` `Mentor`: name, role, photo)."""

    class Meta(MentorSerializer.Meta):
        fields = ("id", "name", "role", "bio", "photo")


class CourseListSerializer(serializers.ModelSerializer):
    mentor = MentorSerializer()
    cover = serializers.SerializerMethodField()
    certificate = serializers.BooleanField(read_only=True)
    students = serializers.SerializerMethodField()
    lesson_count = serializers.IntegerField(read_only=True)
    rating = serializers.SerializerMethodField()
    review_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Course
        fields = (
            "id",
            "title",
            "category",
            "access",
            "price",
            "cover",
            "level",
            "mentor",
            "hours",
            "students",
            "certificate",
            "summary",
            "lesson_count",
            "rating",
            "review_count",
        )

    def get_cover(self, obj) -> str | None:
        return media_url(self.context.get("request"), obj.cover)

    def get_students(self, obj) -> int:
        # O'qiyotganlar soni 5-bosqichda (Enrollment) hisoblanadi.
        return getattr(obj, "student_count", 0)

    def get_rating(self, obj) -> float:
        return round(obj.rating_avg, 1) if obj.rating_avg else 0


class RequirementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Requirement
        fields = ("text", "kind")


class LessonOutlineSerializer(serializers.ModelSerializer):
    """Kurs sahifasidagi reja: dars mazmuni (video, matn, savollar) bu yerda yo'q —
    yozilganlarga alohida `.../material` endpointi (7-bosqich)."""

    number = serializers.SerializerMethodField()

    class Meta:
        model = Lesson
        fields = ("id", "number", "type", "title", "duration_min")

    def get_number(self, obj) -> str:
        return obj.number


class ModuleSerializer(serializers.ModelSerializer):
    duration = serializers.SerializerMethodField()
    exam_id = serializers.SerializerMethodField()
    lessons = serializers.SerializerMethodField()

    class Meta:
        model = Module
        fields = ("id", "title", "duration", "exam_id", "lessons")

    def _numbered(self, obj):
        lessons = list(obj.lessons.all())
        for index, lesson in enumerate(lessons, start=1):
            lesson.number = f"{obj.position}.{index}"
        return lessons

    def get_duration(self, obj) -> str:
        return obj.duration_label or format_minutes(60 * sum(l.duration_min for l in obj.lessons.all()))

    def get_exam_id(self, obj) -> str | None:
        exam = getattr(obj, "exam", None)
        return str(exam.id) if exam else None

    @extend_schema_field(LessonOutlineSerializer(many=True))
    def get_lessons(self, obj):
        return LessonOutlineSerializer(self._numbered(obj), many=True).data


class ReviewSerializer(serializers.ModelSerializer):
    date = serializers.DateTimeField(source="created_at", format="%Y-%m-%d")

    class Meta:
        model = Review
        fields = ("id", "author", "rating", "date", "text")


class CourseDetailSerializer(CourseListSerializer):
    video_url = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    outcomes = serializers.SerializerMethodField()
    topics = serializers.SerializerMethodField()
    requirements = RequirementSerializer(many=True)
    curriculum = serializers.SerializerMethodField()
    reviews = ReviewSerializer(many=True)

    class Meta(CourseListSerializer.Meta):
        fields = CourseListSerializer.Meta.fields + (
            "video_url",
            "description",
            "outcomes",
            "requirements",
            "curriculum",
            "reviews",
            "topics",
        )

    def get_video_url(self, obj) -> str | None:
        return media_url(self.context.get("request"), obj.intro_video, obj.intro_video_url)

    def get_description(self, obj) -> list[str]:
        return paragraphs(obj.description)

    def get_outcomes(self, obj) -> list[str]:
        return lines(obj.outcomes)

    def get_topics(self, obj) -> list[str]:
        return lines(obj.topics)

    @extend_schema_field(ModuleSerializer(many=True))
    def get_curriculum(self, obj):
        modules = list(obj.modules.all())
        for position, module in enumerate(modules, start=1):
            module.position = position
        return ModuleSerializer(modules, many=True, context=self.context).data
