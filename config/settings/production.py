"""Server sozlamalari (gunicorn, `config.wsgi`). Deploy tartibi — docs/DEPLOY.md."""
from .base import *  # noqa: F401,F403
from .base import BASE_DIR, LOGGING, MIDDLEWARE, env

DEBUG = False
SECRET_KEY = env("SECRET_KEY")  # .env da bo'lmasa ishga tushmaydi

# HTTPS proksi (nginx yoki tashqi) orqasida: sxemani X-Forwarded-Proto dan oladi.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
# HTTP → HTTPS yo'naltirishni odatda proksi qiladi; proksi qilmasa .env da True.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
# HTTPS ishlashi tekshirilgandan keyin yoqiladi (masalan 31536000) — orqaga qaytarib bo'lmaydi.
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)

# Admin (Unfold) va Swagger statikasi — WhiteNoise, nginx sozlamasiga bog'liq emas.
MIDDLEWARE = [MIDDLEWARE[0], "whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE[1:]]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Yuklangan fayllar (`media/`) — odatda nginx beradi. Proksi to'g'ri gunicorn'ga uzatsa (nginx'siz) — True.
# `private_media/` hech qachon ochilmaydi (fayllar faqat API orqali).
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=False)

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOGGING["handlers"]["file"] = {
    "class": "logging.handlers.RotatingFileHandler",
    "filename": LOG_DIR / "app.log",
    "maxBytes": 10 * 1024 * 1024,
    "backupCount": 5,
    "formatter": "plain",
    "encoding": "utf-8",
}
LOGGING["root"]["handlers"] = ["console", "file"]
