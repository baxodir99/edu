from .base import *  # noqa: F401,F403

DEBUG = False
TESTING = True
SECRET_KEY = "test-only"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "test"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Testlarda tashqi tizimlarga so'rov ketmaydi; .env dagi qiymatlar ta'sir qilmaydi.
INTEGRATION_MODE = "mock"
VERIFICATION_TEST_CODE = ""
IIV_URL = "http://iiv.test/compress"
SMS_URL = "http://sms.test:13010"
SMS_LOGIN = "test"
SMS_PASSWORD = "secret-pass"

# Test chiqishida faqat xatolar: kutilgan 4xx/5xx loglari natijani ko'mib yubormasin
LOGGING = {"version": 1, "disable_existing_loggers": False, "root": {"handlers": [], "level": "CRITICAL"}}

# Testlar fayllarni vaqtinchalik papkaga yozadi
import tempfile as _tempfile

MEDIA_ROOT = _tempfile.mkdtemp(prefix="edu-media-")
PRIVATE_MEDIA_ROOT = _tempfile.mkdtemp(prefix="edu-private-")
