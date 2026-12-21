"""Umumiy sozlamalar. Sirlar va manzillar faqat .env da (.env.example ga qarang)."""
from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="dev-only-not-secret")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

DJANGO_APPS = [
    "unfold",
    "unfold.contrib.forms",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    "anymail",
]
LOCAL_APPS = [
    "apps.common",
    "apps.integrations",
    "apps.accounts",
    "apps.authentication",
    "apps.staff",
    "apps.backoffice",
    "apps.discussions",
    "apps.courses",
    "apps.admissions",
    "apps.learning",
    "apps.payments",
    "apps.uploads",
    "apps.siteconfig",
    "apps.certificates",
    "apps.notifications",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# PostgreSQL: DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT (sysadmin beradi; parolni kodlash shart emas)
# yoki DATABASE_URL. Ikkalasi ham bo'lmasa — lokal SQLite.
if env("DB_NAME", default=""):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER", default=""),
        "PASSWORD": env("DB_PASSWORD", default=""),
        "HOST": env("DB_HOST", default="127.0.0.1"),
        "PORT": env("DB_PORT", default="5432"),
        "CONN_MAX_AGE": 60,
    }}
else:
    DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Urinishlar hisoblagichi (login, SMS, IIV) keshda turadi. Bir nechta worker
# bo'lsa umumiy kesh kerak (CACHE_URL=redis://...), aks holda har worker o'zicha sanaydi.
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://edu")}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "apps.accounts.validators.PasswordPolicyValidator"},
]

LANGUAGE_CODE = "uz"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "static"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
# Shaxsiy hujjatlar (diplom, sertifikat): veb-server bermaydi, faqat xodimga view orqali.
PRIVATE_MEDIA_ROOT = env.path("PRIVATE_MEDIA_ROOT", default=BASE_DIR / "private_media")

APPEND_SLASH = False
LOGIN_REDIRECT_URL = "/admin/"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["djangorestframework_camel_case.render.CamelCaseJSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "djangorestframework_camel_case.parser.CamelCaseJSONParser",
        "djangorestframework_camel_case.parser.CamelCaseMultiPartParser",
        "djangorestframework_camel_case.parser.CamelCaseFormParser",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.exception_handler",
    "UNAUTHENTICATED_USER": None,
}

# Kalitlari UUID bo'lgan lug'atlar (savolId → javob, qismId → daraja) snake_case'ga aylantirilmasin:
# aks holda "80623e32-…" → "80623e_32-…" bo'lib buziladi.
JSON_CAMEL_CASE = {
    "JSON_UNDERSCOREIZE": {"no_underscore_before_number": False, "ignore_fields": ("answers", "ratings", "comments"),
                           "ignore_keys": None},
}

# Admin panel (`/api/admin/v1`) sessiyasi: access 15 daqiqa, refresh 6 soat — keyin qayta kirish
# (foydalanuvchi qarori, 2026-12-15). Talabaniki — SIMPLE_JWT.
ADMIN_ACCESS_MINUTES = env.int("ADMIN_ACCESS_MINUTES", default=15)
ADMIN_REFRESH_HOURS = env.int("ADMIN_REFRESH_HOURS", default=6)
# Admin panelga kirish: email/telefon + parol, keyin emailga kod (ikki bosqich). False — kodsiz (lokal sinov uchun).
ADMIN_LOGIN_EMAIL_CODE = env.bool("ADMIN_LOGIN_EMAIL_CODE", default=True)

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "USER_ID_FIELD": "id",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Baholovchilar malaka oshirish platformasi — API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "drf_spectacular.contrib.djangorestframework_camel_case.camelize_serializer_fields",
    ],
    # bir xil nomli "kind" maydonlari (har xil tanlovlar)
    "ENUM_NAME_OVERRIDES": {
        "MediaKindEnum": "apps.uploads.models.MediaKind",
        "PartMediaKindEnum": "apps.courses.models.MediaKind",
        "QuizQuestionKindEnum": "apps.courses.models.QuizQuestionKind",
        "RequirementKindEnum": "apps.courses.models.RequirementKind",
    },
}

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
# Frontend `withCredentials` bilan so'rasa ham ishlasin: javobda aniq origin + credentials (`*` bilan brauzer rad etadi).
# API'ga kirish JWT bilan — cookie bilan kirib bo'lmaydi, shuning uchun xavfsiz.
CORS_ALLOW_CREDENTIALS = True

# --- Tashqi tizimlar --------------------------------------------------------
# mock — tarmoqqa chiqmaydi (lokal va testlar); real — haqiqiy xizmatlar.
INTEGRATION_MODE = env("INTEGRATION_MODE", default="mock")

# IIV (shaxsni JShShIR + pasport bo'yicha aniqlash) — registration bilan bir xil manba.
IIV_URL = env("IIV_URL", default="")
IIV_TIMEOUT = env.int("IIV_TIMEOUT", default=8)

# Billing (invoice) — registration bilan bir xil shlyuz (birdarcha). Malaka oshirish
# xizmati uchun SERVICE_ID registration .env idan olinadi.
BILLING_URL = env("BILLING_URL", default="")              # oxiri "/" bilan: .../  (login, invoice-create)
BILLING_LOGIN = env("BILLING_LOGIN", default="")
BILLING_PASSWORD = env("BILLING_PASSWORD", default="")
BILLING_SERVICE_ID = env("BILLING_SERVICE_ID", default="")
BILLING_CHECK_URL = env("BILLING_CHECK_URL", default="https://api.billing.birdarcha.uz/v2/invoice")
BILLING_CHECK_TOKEN = env("BILLING_CHECK_TOKEN", default="")
BILLING_WEBHOOK_TOKEN = env("BILLING_WEBHOOK_TOKEN", default="")   # billing callback'idagi Bearer
BILLING_TIMEOUT = env.int("BILLING_TIMEOUT", default=15)
INVOICE_VALID_DAYS = env.int("INVOICE_VALID_DAYS", default=30)
# Invoice izohining boshi (billing'da edu to'lovlarini ajratish uchun; registration'dagi NOTE_TEXT o'rnida).
# To'liq izoh: "<BILLING_NOTE_TEXT>: <kurs> (<guruh>)".
# Faqat mock rejimda (lokal): `payUrl` o'rniga beriladigan manzil — frontend to'lov tugmasini sinashi uchun.
BILLING_MOCK_PAY_URL = env("BILLING_MOCK_PAY_URL", default="https://edu.ilmiymarkaz.uz")
BILLING_NOTE_TEXT = env("BILLING_NOTE_TEXT", default="") or "Malaka oshirish"

# Ariza uchun yuklanadigan fayl (til sertifikati)
UPLOAD_MAX_MB = env.int("UPLOAD_MAX_MB", default=5)

# SMS — UZBMB Kannel gateway (registration bilan bir xil).
SMS_URL = env("SMS_URL", default="")
SMS_LOGIN = env("SMS_LOGIN", default="")
SMS_PASSWORD = env("SMS_PASSWORD", default="")

# Sinov uchun doimiy SMS kodi (masalan 000000). Faqat lokal va test server uchun;
# DEBUG=False da `manage.py check` ogohlantiradi.
VERIFICATION_TEST_CODE = env("VERIFICATION_TEST_CODE", default="")

# Email — Brevo (django-anymail), uzpro bilan bir xil.
BREVO_API_KEY = env("BREVO_API_KEY", default="")
ANYMAIL = {"BREVO_API_KEY": BREVO_API_KEY}
EMAIL_BACKEND = (
    "anymail.backends.brevo.EmailBackend"
    if BREVO_API_KEY
    else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="") or "noreply@localhost"
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# Talabalarni Excel'dan guruhga biriktirish: yangi talabaga login va parol yuboriladimi (9e).
CANDIDATE_IMPORT_SMS = env.bool("CANDIDATE_IMPORT_SMS", default=True)
CANDIDATE_IMPORT_EMAIL = env.bool("CANDIDATE_IMPORT_EMAIL", default=True)
# talabaga bildirishnomalar (10c): kanalni butunlay o'chirish; sayt ichidagisi doim yoziladi
NOTIFY_SMS = env.bool("NOTIFY_SMS", default=True)
NOTIFY_EMAIL = env.bool("NOTIFY_EMAIL", default=True)
# Talaba sayti manzili (xabarlarda), masalan https://edu.ilmiymarkaz.uz
SITE_URL = env("SITE_URL", default="")
# Backendning ochiq manzili (masalan https://api.edu.ilmiymarkaz.uz) — sertifikat QR kodi PDF faylga olib boradi:
# BACKEND_URL/api/v1/certificates/verify/{code}/pdf.
BACKEND_URL = env("BACKEND_URL", default="")
# Yagona tekshirish sahifasi (verification) tayyor bo'lganda: QR manzili shabloni, `{code}` — tekshirish kodi.
CERTIFICATE_VERIFY_URL = env("CERTIFICATE_VERIFY_URL", default="")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

from .unfold import UNFOLD  # noqa: E402,F401
