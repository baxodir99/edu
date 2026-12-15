from django.urls import path

from . import views

urlpatterns = [
    path("groups/<str:group_id>/chat", views.ChatView.as_view()),
    path("groups/<str:group_id>/chat/messages", views.MessagesView.as_view()),
    path("chat/messages/<str:message_id>", views.MessageView.as_view()),
    path("chat/messages/<str:message_id>/report", views.ReportView.as_view()),
]
