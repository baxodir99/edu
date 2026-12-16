from django.urls import path

from . import views

urlpatterns = [
    path("me/notifications", views.NotificationsView.as_view()),
]
