from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

api_v1 = [
    path("auth/", include("apps.authentication.api.urls")),
    path("", include("apps.accounts.api.urls")),
    path("", include("apps.courses.api.urls")),
    path("", include("apps.admissions.api.urls")),
    path("", include("apps.learning.api.urls")),
    path("", include("apps.payments.api.urls")),
    path("", include("apps.discussions.api.urls")),
    path("", include("apps.certificates.api.urls")),
    path("", include("apps.notifications.api.urls")),
]

urlpatterns = [
    path("admin/files/", include("apps.admissions.files")),
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
    path("api/admin/v1/", include("apps.backoffice.api.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, "SERVE_MEDIA", False):          # serverda nginx'siz (production.py)
    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
