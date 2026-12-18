from django.urls import path

from . import views

urlpatterns = [
    path("courses", views.CourseListView.as_view()),
    path("courses/<str:course_id>", views.CourseDetailView.as_view()),
    path("mentors", views.MentorListView.as_view()),
]
