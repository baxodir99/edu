from django.urls import path

from . import views

urlpatterns = [
    path("courses/<str:course_id>/groups", views.CourseGroupsView.as_view()),
    path("applicant/profile", views.ApplicantProfileView.as_view()),
    path("applications", views.ApplicationsView.as_view()),
    path("applications/<str:application_id>/reinvoice", views.ReinvoiceView.as_view()),
]
