from django.urls import path

from . import views

urlpatterns = [
    path("certificates", views.MyCertificatesView.as_view()),
    path("certificates/verify/<str:code>", views.VerifyView.as_view()),
    path("certificates/verify/<str:code>/pdf", views.VerifyPdfView.as_view()),
    path("certificates/<str:pk>/pdf", views.MyCertificatePdfView.as_view()),
]
