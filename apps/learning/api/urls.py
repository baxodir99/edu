from django.urls import path

from . import views

urlpatterns = [
    path("courses/<str:course_id>/enroll", views.EnrollView.as_view()),
    path("enrollments", views.EnrollmentsView.as_view()),
    path("courses/<str:course_id>/enrollment", views.EnrollmentView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/progress", views.ProgressView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/complete", views.CompleteView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/material", views.MaterialView.as_view()),
]
