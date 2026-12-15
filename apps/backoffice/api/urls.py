"""`/api/admin/v1/...` — admin panel API (9a-bosqich). docs/API.md, "Admin API" bo'limi."""
from django.urls import path

from . import (
    applications, auth, candidates, content, courses, dashboard, discussions, exams, groups, live, tasks,
)

urlpatterns = [
    path("auth/email/send", auth.EmailSendView.as_view()),
    path("auth/email/verify", auth.EmailVerifyView.as_view()),
    path("auth/login", auth.LoginView.as_view()),
    path("auth/refresh", auth.RefreshView.as_view()),
    path("auth/logout", auth.LogoutView.as_view()),
    path("me", auth.MeView.as_view()),

    path("dashboard", dashboard.DashboardView.as_view()),
    path("audit", dashboard.AuditListView.as_view()),

    path("applications", applications.ApplicationListView.as_view()),
    path("applications/<str:pk>", applications.ApplicationDetailView.as_view()),
    path("applications/<str:pk>/certificate", applications.CertificateView.as_view()),
    path("applications/<str:pk>/approve", applications.ApproveView.as_view()),
    path("applications/<str:pk>/reject", applications.RejectView.as_view()),

    path("groups", groups.GroupListView.as_view()),
    path("groups/<str:pk>", groups.GroupDetailView.as_view()),
    path("groups/<str:pk>/candidates", groups.GroupCandidatesView.as_view()),
    path("groups/<str:pk>/progress", groups.GroupProgressView.as_view()),
    path("groups/<str:pk>/progress/export", groups.GroupProgressExportView.as_view()),

    path("candidates", candidates.CandidateListView.as_view()),
    path("candidates/sms", candidates.SmsView.as_view()),
    path("candidates/<str:pk>", candidates.CandidateDetailView.as_view()),
    path("candidates/<str:pk>/tasks", candidates.CandidateTasksView.as_view()),
    path("candidates/<str:pk>/exams", candidates.CandidateExamsView.as_view()),
    path("candidates/<str:pk>/quizzes", candidates.CandidateQuizzesView.as_view()),
    path("candidates/<str:pk>/attendance", candidates.CandidateAttendanceView.as_view()),
    path("candidates/<str:pk>/move", candidates.MoveView.as_view()),
    path("candidates/<str:pk>/extra-attempt", candidates.ExtraAttemptView.as_view()),

    path("tasks", tasks.TaskListView.as_view()),
    path("tasks/<str:pk>", tasks.TaskDetailView.as_view()),
    path("tasks/<str:pk>/accept", tasks.TaskAcceptView.as_view()),
    path("tasks/<str:pk>/return", tasks.TaskReturnView.as_view()),

    path("live-sessions", live.SessionListView.as_view()),
    path("live-sessions/<str:pk>", live.SessionDetailView.as_view()),
    path("live-sessions/<str:pk>/held", live.HeldView.as_view()),
    path("live-sessions/<str:pk>/attendance", live.AttendanceView.as_view()),

    path("discussions", discussions.DiscussionListView.as_view()),
    path("discussions/reports", discussions.ReportListView.as_view()),
    path("discussions/reports/<str:pk>/reject", discussions.ReportRejectView.as_view()),
    path("discussions/messages/<str:pk>", discussions.MessageDeleteView.as_view()),
    path("discussions/messages/<str:pk>/pin", discussions.PinView.as_view()),
    path("discussions/messages/<str:pk>/hide", discussions.HideView.as_view()),
    path("discussions/<str:pk>", discussions.DiscussionDetailView.as_view()),
    path("discussions/<str:pk>/messages", discussions.DiscussionMessagesView.as_view()),
    path("discussions/<str:pk>/close", discussions.CloseView.as_view()),

    # 9c: kurslar va kontent
    path("courses", courses.CourseListView.as_view()),
    path("courses/<str:pk>", courses.CourseDetailView.as_view()),
    path("courses/<str:pk>/publish", courses.CoursePublishView.as_view()),
    path("courses/<str:pk>/modules", content.ModuleListView.as_view()),
    path("courses/<str:pk>/modules/order", content.ModuleOrderView.as_view()),
    path("mentors", courses.MentorListView.as_view()),
    path("modules/<str:pk>", content.ModuleDetailView.as_view()),
    path("modules/<str:pk>/lessons", content.LessonListView.as_view()),
    path("modules/<str:pk>/lessons/order", content.LessonOrderView.as_view()),
    path("modules/<str:pk>/exam", exams.ModuleExamView.as_view()),
    path("lessons/<str:pk>", content.LessonDetailView.as_view()),
    path("lessons/<str:pk>/material", content.LessonMaterialView.as_view()),
    path("lessons/<str:pk>/quiz", content.LessonQuizView.as_view()),
    path("lessons/<str:pk>/assignment", content.LessonAssignmentView.as_view()),
    path("exams", exams.ExamListView.as_view()),
    path("exams/<str:pk>", exams.ExamDetailView.as_view()),
    path("exams/<str:pk>/questions", exams.QuestionListView.as_view()),
    path("exams/<str:pk>/questions/template", exams.QuestionTemplateView.as_view()),
    path("exams/<str:pk>/questions/import", exams.QuestionImportView.as_view()),
    path("exam-questions/<str:pk>", exams.QuestionDetailView.as_view()),
    path("uploads", content.UploadView.as_view()),
]
