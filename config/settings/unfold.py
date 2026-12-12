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
