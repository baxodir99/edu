from django.urls import path

from . import views

urlpatterns = [
    path("captcha", views.CaptchaView.as_view()),
    path("citizen", views.CitizenLookupView.as_view()),
    path("sms/send", views.SmsSendView.as_view()),
    path("register", views.RegisterView.as_view()),
    path("login", views.LoginView.as_view()),
    path("refresh", views.RefreshView.as_view()),
    path("logout", views.LogoutView.as_view()),
    path("password/reset", views.PasswordResetView.as_view()),
]
