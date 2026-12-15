from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from unfold.admin import ModelAdmin, StackedInline
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import CitizenProfile, User

admin.site.unregister(Group)


class CitizenInline(StackedInline):
    model = CitizenProfile
    can_delete = False
    extra = 0
    readonly_fields = [f.name for f in CitizenProfile._meta.fields if f.name not in ("id", "user")]
    fields = readonly_fields


class CreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("phone",)


class ChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = ChangeForm
    add_form = CreationForm
    change_password_form = AdminPasswordChangeForm
    inlines = [CitizenInline]

    list_display = ("phone", "full_name", "email", "kind", "role", "is_active", "date_joined")
    list_filter = ("kind", "role", "is_active")
    search_fields = ("phone", "full_name", "email", "citizen__pinfl")
    ordering = ("-date_joined",)
    readonly_fields = ("last_login", "date_joined")

    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        ("Ma'lumotlar", {"fields": ("full_name", "email", "kind", "role", "is_active", "is_superuser")}),
        ("Vaqtlar", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("phone", "password1", "password2")}),
    )
    filter_horizontal = ()

    def get_inlines(self, request, obj):
        return self.inlines if obj and hasattr(obj, "citizen") else []


@admin.register(CitizenProfile)
class CitizenProfileAdmin(ModelAdmin):
    list_display = ("pinfl", "full_name", "passport", "user", "verified_at")
    search_fields = ("pinfl", "last_name", "first_name", "user__phone")
    readonly_fields = [f.name for f in CitizenProfile._meta.fields]

    def has_add_permission(self, request):
        return False
