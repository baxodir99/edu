from django.urls import path

from . import views

urlpatterns = [
    path("courses/<str:course_id>/enroll", views.EnrollView.as_view()),
    path("enrollments", views.EnrollmentsView.as_view()),
    path("me/stats", views.StatsView.as_view()),
    path("courses/<str:course_id>/enrollment", views.EnrollmentView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/progress", views.ProgressView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/complete", views.CompleteView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/material", views.MaterialView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/check", views.CheckView.as_view()),
    path("courses/<str:course_id>/lessons/<str:lesson_id>/submission", views.SubmissionView.as_view()),
    path("courses/<str:course_id>/quizzes/<str:quiz_id>", views.QuizView.as_view()),
    path("courses/<str:course_id>/quizzes/<str:quiz_id>/access", views.QuizAccessView.as_view()),
    path("courses/<str:course_id>/quizzes/<str:quiz_id>/attempts", views.AttemptsView.as_view()),
    path("courses/<str:course_id>/quizzes/<str:quiz_id>/attempt", views.CurrentAttemptView.as_view()),
    path("courses/<str:course_id>/quizzes/<str:quiz_id>/result", views.ResultView.as_view()),
    path("courses/<str:course_id>/final-exam", views.FinalExamView.as_view()),
    path("courses/<str:course_id>/final-exam/attempts", views.FinalAttemptsView.as_view()),
    path("courses/<str:course_id>/final-exam/attempt", views.FinalCurrentAttemptView.as_view()),
    path("courses/<str:course_id>/final-exam/result", views.FinalResultView.as_view()),
    path("attempts/<str:attempt_id>/answers/<str:question_id>", views.AnswerView.as_view()),
    path("attempts/<str:attempt_id>/ratings/<str:sample_id>", views.RatingView.as_view()),
    path("attempts/<str:attempt_id>/submit", views.SubmitView.as_view()),
]
