from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])
# Lokal: frontendchining istalgan dev porti (5173–5176, 3000–3001 va h.k.) ulanadi; credentials — base.py.
# Serverda (production) bunday emas — faqat .env dagi CORS_ALLOWED_ORIGINS.
CORS_ALLOW_ALL_ORIGINS = True
