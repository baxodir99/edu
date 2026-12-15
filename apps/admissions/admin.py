"""Qabul: guruhlar va arizalarni ko'rib chiqish.

Ariza sahifasida admin talaba ma'lumotini ko'radi va "Qaror" maydonida
tasdiqlaydi yoki sabab yozib rad etadi. Ro'yxatda bir nechtasini birdan
tasdiqlash amali bor.
"""
from django import forms
from django.contrib import admin, messages
from django.db.models import Count, Q
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action
from unfold.widgets import UnfoldAdminSelectWidget

from apps.learning.models import LiveSession
from apps.payments.models import Invoice

from .files import private_url
from .models import Application, ApplicationStatus, CourseGroup
from .services import applications as service


class LiveSessionInline(TabularInline):
    """Jonli darslar qatori avtomatik yaratiladi; admin vaqt, havola va yozuvni qo'yadi.
    "O'tkazildi" — "Jonli darslar" sahifasidagi amal bilan."""

    model = LiveSession
    extra = 0
    can_delete = False
    fields = ("lesson_label", "starts_at", "join_url", "recording_url", "held")
    readonly_fields = ("lesson_label", "held")
    verbose_name_plural = "jonli darslar (o'tkazildi — \"Jonli darslar\" sahifasida)"

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("lesson__module")

    @admin.display(description="jonli dars")
    def lesson_label(self, obj):
        return f"{obj.lesson.module.order}-bo'lim · {obj.lesson.title}"

    @admin.display(description="o'tkazildi", boolean=True)
    def held(self, obj):
        return obj.is_held


@admin.register(CourseGroup)
class CourseGroupAdmin(ModelAdmin):
    inlines = [LiveSessionInline]
    list_display = ("title", "course", "starts_on", "ends_on", "seats", "pending_total",
                    "approved_total", "admission", "is_published")
    list_filter = ("course", "is_published")
    search_fields = ("title", "course__title")
    autocomplete_fields = ("course", "mentors")
    fieldsets = (
        (None, {"fields": ("course", "title", "is_published", "mentors")}),
        ("Sanalar", {"fields": ("starts_on", "ends_on", "admission_opens_at", "admission_closes_at")}),
        ("O'rinlar", {"fields": ("capacity",),
                      "description": "O'rin qo'shilsa yoki qabul muddati uzaytirilsa, joy to'lgani uchun yopilgan "
                                     "(ilgari tasdiqlangan) talabalarga \"joy ochildi\" SMS ketadi."}),
    )

    def save_model(self, request, obj, form, change):
        old = CourseGroup.objects.filter(pk=obj.pk).values("capacity", "admission_closes_at").first() if change else None
        super().save_model(request, obj, form, change)
        if old:
            sent = service.group_changed(obj, old["capacity"], old["admission_closes_at"])
            if sent:
                self.message_user(request, f"\"Joy ochildi\" SMS yuborildi: {sent} talaba.", messages.INFO)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("course").annotate(
            pending=Count("applications", filter=Q(applications__status=ApplicationStatus.PENDING)),
            approved=Count("applications", filter=Q(applications__status=ApplicationStatus.APPROVED)),
            paid=Count("applications", filter=Q(applications__paid_at__isnull=False)),
        )

    def _applications_link(self, obj, status, count):
        url = reverse("admin:admissions_application_changelist")
        return format_html('<a href="{}?group__id__exact={}&status__exact={}">{}</a>', url, obj.pk, status, count)

    @admin.display(description="o'rin (to'lagan / jami)")
    def seats(self, obj):
        return f"{obj.paid} / {obj.capacity}"

    @admin.display(description="kutilmoqda", ordering="pending")
    def pending_total(self, obj):
        return self._applications_link(obj, ApplicationStatus.PENDING, obj.pending)

    @admin.display(description="tasdiqlangan", ordering="approved")
    def approved_total(self, obj):
        return self._applications_link(obj, ApplicationStatus.APPROVED, obj.approved)

    @admin.display(description="qabul", boolean=True)
    def admission(self, obj):
        return obj.admission_open()


DECISIONS = [("", "— o'zgartirmaslik —"), ("approve", "Tasdiqlash"), ("reject", "Rad etish")]


class ApplicationReviewForm(forms.ModelForm):
    decision = forms.ChoiceField(label="Qaror", choices=DECISIONS, required=False,
                                 widget=UnfoldAdminSelectWidget)

    class Meta:
        model = Application
        fields = ("reject_reason",)

    def clean(self):
        data = super().clean()
        decision, app = data.get("decision"), self.instance
        if decision == "approve":
            if app.status != ApplicationStatus.PENDING:
                raise forms.ValidationError("Faqat ko'rib chiqilayotgan arizani tasdiqlash mumkin.")
            if app.group.paid_count >= app.group.capacity:
                raise forms.ValidationError("Guruhda bo'sh o'rin qolmadi.")
        elif decision == "reject":
            if not (data.get("reject_reason") or "").strip():
                self.add_error("reject_reason", "Rad etish sababini yozing — u talabaga ko'rsatiladi.")
            if app.status == ApplicationStatus.REJECTED:
                raise forms.ValidationError("Ariza allaqachon rad etilgan.")
            if app.paid_at:
                raise forms.ValidationError("To'langan arizani rad etib bo'lmaydi.")
        return data


class InvoiceInline(TabularInline):
    model = Invoice
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ("number", "amount", "status", "expires_at", "paid_at", "needs_attention")
    readonly_fields = fields
    verbose_name_plural = "invoice'lar"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Application)
class ApplicationAdmin(ModelAdmin):
    inlines = [InvoiceInline]
    form = ApplicationReviewForm
    list_display = ("candidate_name", "candidate_phone", "group", "status", "created_at", "paid")
    list_filter = ("status", "group__course", "group")
    search_fields = ("candidate__full_name", "candidate__phone", "candidate__citizen__pinfl", "group__title")
    list_select_related = ("candidate", "group")
    readonly_fields = ("candidate_info", "group", "status", "certificate", "created_at",
                       "reviewed_by", "reviewed_at", "approved_at", "closed_reason", "paid_at")
    fieldsets = (
        ("Talaba", {"fields": ("candidate_info", "certificate")}),
        ("Ariza", {"fields": ("group", "status", "created_at", "reviewed_by", "reviewed_at", "approved_at",
                              "closed_reason", "paid_at")}),
        ("Qaror", {"fields": ("decision", "reject_reason")}),
    )
    actions = ["approve_selected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="F.I.Sh.", ordering="candidate__full_name")
    def candidate_name(self, obj):
        return obj.candidate.full_name

    @admin.display(description="telefon")
    def candidate_phone(self, obj):
        return obj.candidate.phone

    @admin.display(description="to'langan", boolean=True)
    def paid(self, obj):
        return obj.paid_at is not None

    @admin.display(description="talaba")
    def candidate_info(self, obj):
        user, citizen = obj.candidate, getattr(obj.candidate, "citizen", None)
        rows = [("F.I.Sh.", user.full_name), ("Telefon", user.phone), ("Email", user.email or "—")]
        if citizen:
            rows += [("JShShIR", citizen.pinfl), ("Pasport", f"{citizen.passport_series} {citizen.passport_number}")]
        return format_html_join("", "<div><b>{}:</b> {}</div>", rows)

    @admin.display(description="til sertifikati")
    def certificate(self, obj):
        if not obj.language_certificate:
            return "—"
        return format_html('<a href="{}" target="_blank" class="underline">ochish</a>', private_url("certificate", obj))

    def save_model(self, request, obj, form, change):
        decision = form.cleaned_data.get("decision")
        if decision == "approve":
            service.approve(obj, request.user)
        elif decision == "reject":
            service.reject(obj, request.user, form.cleaned_data["reject_reason"])
        # qaror tanlanmasa hech narsa o'zgarmaydi (sabab matni ham)

    @action(description="Tanlanganlarni tasdiqlash")
    def approve_selected(self, request, queryset):
        done, skipped = 0, 0
        for application in queryset.select_related("group"):
            try:
                service.approve(application, request.user)
                done += 1
            except ValueError:
                skipped += 1
        self.message_user(request, f"Tasdiqlandi: {done}." + (f" O'tkazib yuborildi: {skipped}." if skipped else ""),
                          messages.SUCCESS if done else messages.WARNING)
