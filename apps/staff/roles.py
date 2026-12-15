"""Boshlang'ich rollar (dizayn bo'yicha). Ro'yxat `migrations/_roles.py` da (migratsiyalar ham undan oladi).

Mentor — rol emas, guruhga biriktirish (`access.MENTOR_PERMISSIONS`). Qolgan rollarni admin o'zi
yaratadi yoki bularning ruxsatlarini o'zgartiradi (9c — rollar API'si).
"""
from .migrations._roles import DEFAULT_ROLES, SUPER_ADMIN  # noqa: F401
