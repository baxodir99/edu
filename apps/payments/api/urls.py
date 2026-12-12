from django.urls import path

from . import views

urlpatterns = [
    path("payments", views.PaymentListView.as_view()),
    path("payments/billing/webhook", views.BillingWebhookView.as_view()),
    path("payments/<str:invoice_id>", views.PaymentDetailView.as_view()),
    path("payments/<str:invoice_id>/mock-pay", views.MockPayView.as_view()),
]
