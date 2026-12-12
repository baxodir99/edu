from django.urls import path

from . import views

urlpatterns = [
    path("me", views.MeView.as_view()),
    path("me/password", views.PasswordChangeView.as_view()),
]
