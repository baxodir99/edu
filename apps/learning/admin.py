from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Enrollment


@admin.register(Enrollment)
class EnrollmentAdmin(ModelAdmin):
    list_display = ("user", "course", "group", "status", "created_at")
    list_filter = ("status", "course", "group")
    search_fields = ("user__full_name", "user__phone")
    autocomplete_fields = ("user", "course", "group")
    list_select_related = ("user", "course", "group")
