"""Admin panel (django-unfold) ko'rinishi va menyusi.

Yangi model qo'shilsa — NAVIGATION ga ikonkasi bilan qo'shing.
Ikonkalar: https://fonts.google.com/icons
"""
from django.urls import reverse_lazy

NAVIGATION = [
    {
        "title": "Foydalanuvchilar",
        "separator": True,
        "items": [
            {
                "title": "Foydalanuvchilar",
                "icon": "group",
                "link": reverse_lazy("admin:accounts_user_changelist"),
            },
            {
                "title": "IIV ma'lumotlari",
                "icon": "badge",
                "link": reverse_lazy("admin:accounts_citizenprofile_changelist"),
            },
            {
                "title": "SMS kodlar",
                "icon": "sms",
                "link": reverse_lazy("admin:authentication_phonecode_changelist"),
            },
            {
                "title": "Rollar va ruxsatlar",
                "icon": "admin_panel_settings",
                "link": reverse_lazy("admin:staff_role_changelist"),
            },
            {
                "title": "Sozlamalar",
                "icon": "settings",
                "link": reverse_lazy("admin:siteconfig_siteconfig_changelist"),
            },
            {
                "title": "Amallar jurnali",
                "icon": "history",
                "link": reverse_lazy("admin:staff_auditlog_changelist"),
            },
            {
                "title": "Email kodlar",
                "icon": "mail_lock",
                "link": reverse_lazy("admin:staff_emailcode_changelist"),
            },
        ],
    },
    {
        "title": "Kurs kontenti",
        "separator": True,
        "items": [
            {
                "title": "Kurslar",
                "icon": "school",
                "link": reverse_lazy("admin:courses_course_changelist"),
            },
            {
                "title": "Bo'limlar",
                "icon": "view_list",
                "link": reverse_lazy("admin:courses_module_changelist"),
            },
            {
                "title": "Darslar",
                "icon": "play_lesson",
                "link": reverse_lazy("admin:courses_lesson_changelist"),
            },
            {
                "title": "Bo'lim testlari / yakuniy",
                "icon": "quiz",
                "link": reverse_lazy("admin:courses_exam_changelist"),
            },
            {
                "title": "Savollar banki",
                "icon": "help",
                "link": reverse_lazy("admin:courses_examquestion_changelist"),
            },
            {
                "title": "Imtihon namunalari",
                "icon": "graphic_eq",
                "link": reverse_lazy("admin:courses_examsample_changelist"),
            },
            {
                "title": "Kichik testlar",
                "icon": "checklist",
                "link": reverse_lazy("admin:courses_lessonquiz_changelist"),
            },
            {
                "title": "Kichik test savollari",
                "icon": "live_help",
                "link": reverse_lazy("admin:courses_quizquestion_changelist"),
            },
            {
                "title": "Topshiriqlar",
                "icon": "assignment_turned_in",
                "link": reverse_lazy("admin:courses_lessonassignment_changelist"),
            },
            {
                "title": "Topshiriq qismlari",
                "icon": "headphones",
                "link": reverse_lazy("admin:courses_assignmentpart_changelist"),
            },
            {
                "title": "Yuklangan fayllar",
                "icon": "upload_file",
                "link": reverse_lazy("admin:uploads_media_changelist"),
            },
            {
                "title": "Mentorlar",
                "icon": "person_book",
                "link": reverse_lazy("admin:courses_mentor_changelist"),
            },
            {
                "title": "Sharhlar",
                "icon": "reviews",
                "link": reverse_lazy("admin:courses_review_changelist"),
            },
        ],
    },
    {
        "title": "Qabul va o'qish",
        "separator": True,
        "items": [
            {
                "title": "Guruhlar",
                "icon": "groups",
                "link": reverse_lazy("admin:admissions_coursegroup_changelist"),
            },
            {
                "title": "Jonli darslar",
                "icon": "videocam",
                "link": reverse_lazy("admin:learning_livesession_changelist"),
            },
            {
                "title": "Arizalar",
                "icon": "assignment",
                "link": reverse_lazy("admin:admissions_application_changelist"),
            },
            {
                "title": "Guruh chatlari",
                "icon": "forum",
                "link": reverse_lazy("admin:discussions_groupchat_changelist"),
            },
            {
                "title": "Chat xabarlari",
                "icon": "chat",
                "link": reverse_lazy("admin:discussions_message_changelist"),
            },
            {
                "title": "Shikoyatlar",
                "icon": "flag",
                "link": reverse_lazy("admin:discussions_messagereport_changelist"),
            },
            {
                "title": "Invoice'lar",
                "icon": "receipt_long",
                "link": reverse_lazy("admin:payments_invoice_changelist"),
            },
            {
                "title": "O'qishlar",
                "icon": "school",
                "link": reverse_lazy("admin:learning_enrollment_changelist"),
            },
            {
                "title": "Sertifikatlar",
                "icon": "workspace_premium",
                "link": reverse_lazy("admin:certificates_certificate_changelist"),
            },
            {
                "title": "Bildirishnomalar",
                "icon": "notifications",
                "link": reverse_lazy("admin:notifications_notification_changelist"),
            },
            {
                "title": "Topshiriq javoblari",
                "icon": "rate_review",
                "link": reverse_lazy("admin:learning_tasksubmission_changelist"),
            },
            {
                "title": "Test urinishlari",
                "icon": "fact_check",
                "link": reverse_lazy("admin:learning_examattempt_changelist"),
            },
            {
                "title": "Qo'shimcha urinishlar",
                "icon": "add_task",
                "link": reverse_lazy("admin:learning_examgrant_changelist"),
            },
            {
                "title": "Kichik test javoblari",
                "icon": "quiz",
                "link": reverse_lazy("admin:learning_quizsubmission_changelist"),
            },
        ],
    },
]

UNFOLD = {
    "SITE_TITLE": "Malaka oshirish",
    "SITE_HEADER": "Malaka oshirish platformasi",
    "SITE_SYMBOL": "school",
    "SHOW_HISTORY": True,
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": NAVIGATION,
    },
}
