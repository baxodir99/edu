from django.urls import path

from . import views

urlpatterns = [
    path("courses/<str:course_id>/enroll", views.EnrollView.as_view()),
]
