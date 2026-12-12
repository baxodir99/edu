from .base import *  # noqa: F401,F403
from .base import BASE_DIR, LOGGING, env

DEBUG = False
SECRET_KEY = env("SECRET_KEY")  # .env da bo'lmasa ishga tushmaydi

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True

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
