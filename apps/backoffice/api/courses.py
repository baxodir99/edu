"""Kurslar (`courses`): ro'yxat (tablar), yaratish, ma'lumotlari, tuzilma, nashr; mentorlar (+ bosh sahifa).

Tuzilmani (bo'lim, dars, material, test) o'zgartirish — `content` bo'limi (`content.py`, `exams.py`).
Kurs → bo'lim → dars (kontent kutubxonasi va versiyalar yo'q — foydalanuvchi qarori).
"""
from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.accounts.models import Kind, User
from apps.common.exceptions import ApiError
from apps.courses.api.serializers import media_url
from apps.courses.models import Course, CourseAccess, Mentor, RequirementKind, lines
from apps.courses.services import editor
from apps.learning.models import Enrollment
from apps.staff.services import audit
from apps.uploads.models import MediaKind
from apps.uploads.services import files

from .common import StaffView, get_or_404, page, sort, validated
from .dashboard import course_progress

TAG = ["admin: kurslar"]


def mentor_body(request, mentor):
    if mentor is None:
        return None
    return {"id": mentor.pk, "name": mentor.name, "position": mentor.position,
            "photo": media_url(request, mentor.photo), "user_id": mentor.user_id}


def course_row(request, course, progress=None):
    return {
        "id": course.pk, "title": course.title, "category": course.category, "access": course.access,
        "level": course.level, "mentor": mentor_body(request, course.mentor), "hours": course.hours,
        "price": course.price, "published": course.is_published, "cover": media_url(request, course.cover),
        "modules": course.n_modules, "lessons": course.n_lessons, "candidates": course.n_candidates,
        "groups": course.n_groups, "average_progress": progress, "order": course.order,
        "updated_at": course.updated_at,
    }


def _annotated():
    return Course.objects.select_related("mentor").annotate(
        n_modules=Count("modules", distinct=True), n_lessons=Count("modules__lessons", distinct=True),
        n_candidates=Count("enrollments", distinct=True), n_groups=Count("groups", distinct=True))


def exam_summary(exam):
    if exam is None:
        return None
    return {"id": exam.pk, "question_count": exam.question_count, "attempts": exam.attempts,
            "pass_score": exam.pass_score, "time_limit_min": exam.time_limit_min,
            "bank": exam.bank.count(), "bank_active": exam.bank.filter(active=True).count()}


def structure(course):
    modules = course.modules.prefetch_related("lessons").select_related("exam").order_by("order")
    rows = []
    for module in modules:
        lessons = []
        for lesson in module.lessons.all():
            lessons.append({"id": lesson.pk, "order": lesson.order, "title": lesson.title, "type": lesson.type,
                            "duration_min": lesson.duration_min, "has_material": lesson.material is not None})
        rows.append({"id": module.pk, "order": module.order, "title": module.title,
                     "duration_label": module.duration_label, "lessons": lessons,
                     "exam": exam_summary(getattr(module, "exam", None))})
    return rows


def course_detail(request, course):
    course = _annotated().get(pk=course.pk)
    progress = course_progress(Enrollment.objects.filter(course=course))
    return {
        **course_row(request, course, progress[0]["progress"] if progress else None),
        "summary": course.summary, "description": course.description,
        "outcomes": lines(course.outcomes), "topics": lines(course.topics),
        "requirements": [{"text": r.text, "kind": r.kind} for r in course.requirements.all()],
        "intro_video": media_url(request, course.intro_video), "intro_video_url": course.intro_video_url,
        "modules_tree": structure(course), "issues": editor.issues(course),
    }


class RequirementInput(serializers.Serializer):
    text = serializers.CharField(max_length=300)
    kind = serializers.ChoiceField(choices=RequirementKind.choices, required=False)


class CourseInput(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    category = serializers.CharField(max_length=100)
    access = serializers.ChoiceField(choices=CourseAccess.choices, required=False)
    level = serializers.CharField(max_length=100, required=False)
    mentor_id = serializers.UUIDField()
    hours = serializers.IntegerField(min_value=0, required=False)
    price = serializers.IntegerField(min_value=0, required=False)
    summary = serializers.CharField(max_length=300)
    description = serializers.CharField(required=False, allow_blank=True)
    outcomes = serializers.ListField(child=serializers.CharField(max_length=300, allow_blank=True), required=False)
    topics = serializers.ListField(child=serializers.CharField(max_length=100, allow_blank=True), required=False)
    requirements = RequirementInput(many=True, required=False)
    cover_media_id = serializers.UUIDField(required=False, allow_null=True)
    intro_video_media_id = serializers.UUIDField(required=False, allow_null=True)
    intro_video_url = serializers.URLField(required=False, allow_blank=True)
    order = serializers.IntegerField(min_value=0, required=False)


class CourseListView(StaffView):
    resource = "courses"

    @extend_schema(parameters=[OpenApiParameter("status", description="published | draft"),
                               OpenApiParameter("category"), OpenApiParameter("q"),
                               OpenApiParameter("sort", description="title, createdAt, candidates"),
                               OpenApiParameter("page", int), OpenApiParameter("limit", int)],
                   tags=TAG, summary="Kurslar (`counts`: hammasi / nashr / qoralama)",
                   operation_id="admin_courses_list")
    def get(self, request):
        qs = _annotated()
        params = request.query_params
        if (q := (params.get("q") or "").strip()):
            qs = qs.filter(Q(title__icontains=q) | Q(mentor__name__icontains=q))
        if (category := params.get("category")):
            qs = qs.filter(category=category)
        counts = {"all": qs.count(), "published": qs.filter(is_published=True).count(),
                  "draft": qs.filter(is_published=False).count()}
        if params.get("status") == "published":
            qs = qs.filter(is_published=True)
        elif params.get("status") == "draft":
            qs = qs.filter(is_published=False)
        qs = sort(request, qs, {"title": "title", "createdAt": "created_at", "candidates": "n_candidates"},
                  ("order", "-created_at"))

        def serialize(rows):
            progress = {row["course"]["id"]: row["progress"] for row in course_progress(
                Enrollment.objects.filter(course__in=[c.pk for c in rows]))}
            return [course_row(request, course, progress.get(course.pk)) for course in rows]

        response = page(request, qs, serialize)
        response.data["counts"] = counts
        response.data["categories"] = sorted(set(Course.objects.values_list("category", flat=True)))
        return response

    @extend_schema(request=CourseInput, tags=TAG, summary="Yangi kurs (qoralama)")
    def post(self, request):
        data = validated(CourseInput, request.data)
        course = editor.save_course(Course(), data, request.user)
        audit.record(request, "course.create", f"Kurs yaratdi: {course.title}", course)
        return Response(course_detail(request, course), status=status.HTTP_201_CREATED)


class CourseDetailView(StaffView):
    resource = "courses"

    @extend_schema(tags=TAG, summary="Kurs: ma'lumotlar, tuzilma (bo'limlar → darslar, testlar), nashr tekshiruvi")
    def get(self, request, pk):
        return Response(course_detail(request, get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")))

    @extend_schema(request=CourseInput, tags=TAG, summary="Kurs ma'lumotlarini o'zgartirish (qisman)")
    def patch(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        data = validated(CourseInput, request.data, partial=True)
        editor.save_course(course, data, request.user)
        audit.record(request, "course.update", f"Kursni o'zgartirdi: {course.title}", course,
                     fields=sorted(data))
        return Response(course_detail(request, course))

    @extend_schema(tags=TAG, summary="O'chirish (guruh/talaba bo'lmasa)", responses={204: None})
    def delete(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        title = course.title
        editor.delete_course(course)
        audit.record(request, "course.delete", f"Kursni o'chirdi: {title}", None, course_id=str(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class CoursePublishView(StaffView):
    resource = "courses"
    actions = {"post": "update", "delete": "update"}

    @extend_schema(request=None, tags=TAG, summary="Nashr qilish (xato bo'lsa `422 NOT_READY`, `details.issues`)")
    def post(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        if editor.set_published(course, True):
            audit.record(request, "course.publish", f"Kursni nashr qildi: {course.title}", course)
        return Response(course_detail(request, course))

    @extend_schema(request=None, tags=TAG, summary="Nashrdan olish (saytda ko'rinmaydi)")
    def delete(self, request, pk):
        course = get_or_404(Course.objects.all(), pk, "Kurs topilmadi.")
        if editor.set_published(course, False):
            audit.record(request, "course.unpublish", f"Kursni nashrdan oldi: {course.title}", course)
        return Response(course_detail(request, course))


def mentor_detail(request, mentor, courses=None):
    return {**mentor_body(request, mentor), "bio": mentor.bio, "show_on_landing": mentor.show_on_landing,
            "order": mentor.order, "courses": mentor.courses.count() if courses is None else courses}


class MentorInput(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    position = serializers.CharField(max_length=255, required=False, allow_blank=True)
    bio = serializers.CharField(required=False, allow_blank=True)
    photo_media_id = serializers.UUIDField(required=False, allow_null=True)
    show_on_landing = serializers.BooleanField(required=False)
    order = serializers.IntegerField(min_value=0, required=False)
    user_id = serializers.UUIDField(required=False, allow_null=True)


def _bad(field, message):
    return ApiError("validation_error", message, status_code=status.HTTP_400_BAD_REQUEST, fields={field: [message]})


def save_mentor(mentor, data):
    for field in ("name", "position", "bio", "show_on_landing", "order"):
        if field in data:
            setattr(mentor, field, data[field])
    if data.get("photo_media_id"):
        files.attach(files.resolve(data["photo_media_id"], [MediaKind.IMAGE], "photoMediaId"), mentor, "photo")
    elif "photo_media_id" in data:
        mentor.photo = ""
    if "user_id" in data:
        user = None
        if data["user_id"]:
            user = User.objects.filter(pk=data["user_id"], kind=Kind.STAFF).first()
            if user is None:
                raise _bad("userId", "Xodim topilmadi.")
            if Mentor.objects.filter(user=user).exclude(pk=mentor.pk).exists():
                raise _bad("userId", "Bu xodim boshqa mentorga biriktirilgan.")
        mentor.user = user
    mentor.save()
    return mentor


class MentorListView(StaffView):
    resource = "courses"

    @extend_schema(tags=TAG, summary="Mentorlar (kurs muallifi tanlash va bosh sahifa uchun; tartib bo'yicha)",
                   operation_id="admin_mentors_list")
    def get(self, request):
        qs = Mentor.objects.annotate(n_courses=Count("courses")).order_by("order", "name")
        return Response({"items": [mentor_detail(request, m, m.n_courses) for m in qs]})

    @extend_schema(request=MentorInput, tags=TAG, summary="Mentor qo'shish")
    def post(self, request):
        mentor = save_mentor(Mentor(), validated(MentorInput, request.data))
        audit.record(request, "mentor.create", f"Mentor qo'shdi: {mentor.name}", mentor)
        return Response(mentor_detail(request, mentor, 0), status=status.HTTP_201_CREATED)


class MentorDetailView(StaffView):
    resource = "courses"

    @extend_schema(tags=TAG, summary="Mentor")
    def get(self, request, pk):
        return Response(mentor_detail(request, get_or_404(Mentor.objects.all(), pk, "Mentor topilmadi.")))

    @extend_schema(request=MentorInput, tags=TAG, summary="Mentorni tahrirlash (faqat yuborilgan maydonlar)")
    def patch(self, request, pk):
        mentor = get_or_404(Mentor.objects.all(), pk, "Mentor topilmadi.")
        save_mentor(mentor, validated(MentorInput, request.data, partial=True))
        audit.record(request, "mentor.update", f"Mentorni tahrirladi: {mentor.name}", mentor)
        return Response(mentor_detail(request, mentor))

    @extend_schema(request=None, tags=TAG, summary="Mentorni o'chirish (kursi bo'lsa — 409)")
    def delete(self, request, pk):
        mentor = get_or_404(Mentor.objects.all(), pk, "Mentor topilmadi.")
        if (count := mentor.courses.count()):
            raise ApiError("content_in_use", f"Mentor {count} ta kursga muallif — avval kurslarda almashtiring.",
                           status_code=status.HTTP_409_CONFLICT, usage={"courses": count})
        audit.record(request, "mentor.delete", f"Mentorni o'chirdi: {mentor.name}", mentor)
        mentor.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
