"""Shaxsiy hujjatlarni faqat xodimga berish (admin panel havolalari shu yerga)."""
import mimetypes
import os

from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse

from .models import Application

SOURCES = {
    "certificate": (Application, "language_certificate"),
}


@staff_member_required
def private_file(request, kind, pk):
    if kind not in SOURCES:
        raise Http404
    model, field = SOURCES[kind]
    file = getattr(get_object_or_404(model, pk=pk), field)
    if not file:
        raise Http404
    name = os.path.basename(file.name)
    return FileResponse(file.open("rb"), filename=name, as_attachment=False,
                        content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")


def private_url(kind, obj):
    return reverse("private-file", args=[kind, obj.pk])


urlpatterns = [path("<str:kind>/<uuid:pk>", private_file, name="private-file")]
