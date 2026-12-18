# Serverga qo'yish (11. Infra)

Ubuntu/Debian, Python 3.12, gunicorn + supervisor, nginx, cron. Namuna fayllar — [deploy/](../deploy/).
Quyida `<APP_DIR>` — loyiha papkasi (masalan `/home/<USER>/Projects/edu_back`), `<DOMAIN>` — API domeni.

## Birinchi marta

```bash
# 1. Kod
git clone https://github.com/baxodir99/edu.git <APP_DIR> && cd <APP_DIR>
python3.12 -m venv venv
venv/bin/pip install -r requirements/production.txt

# 2. Baza (PostgreSQL) — parolni o'zingiz o'ylab toping
sudo -u postgres psql -c "CREATE USER edu WITH PASSWORD '<DB_PAROL>';"
sudo -u postgres psql -c "CREATE DATABASE edu OWNER edu;"

# 3. .env  (.env.example dan; quyidagi "Server .env" bo'limi)
cp .env.example .env && nano .env && chmod 600 .env

# 4. Django
export DJANGO_SETTINGS_MODULE=config.settings.production
venv/bin/python manage.py migrate
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py createsuperuser          # login — telefon 998XXXXXXXXX
venv/bin/python manage.py check --deploy           # ogohlantirishlarni o'qing (pastda)

# 5. gunicorn (supervisor)
sudo cp deploy/supervisor.conf /etc/supervisor/conf.d/edu_back.conf   # <APP_DIR>, <USER> ni almashtiring
sudo supervisorctl reread && sudo supervisorctl update && sudo supervisorctl status edu_back
curl -sI http://127.0.0.1:8095/api/docs/ | head -1   # 200

# 6. nginx + HTTPS
sudo cp deploy/nginx.conf /etc/nginx/sites-available/edu_back          # <DOMAIN>, <APP_DIR>
sudo ln -s /etc/nginx/sites-available/edu_back /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d <DOMAIN>

# 7. Cron
crontab -e        # deploy/crontab dagi 3 qator (<APP_DIR> ni almashtiring)
```

Shundan keyin admin `/admin/` ga kirib (yoki admin panel orqali): Sozlamalar (sertifikat imzosi, raqam oralig'i),
mentorlar (bosh sahifadagi 4 ta — `show_on_landing`), kurslar va guruhlar. `seed_demo` serverda ISHLATILMAYDI.

## Yangilash

```bash
cd <APP_DIR> && bash deploy/deploy.sh     # pull → pip → migrate → collectstatic → check → restart
```

## Server .env

| Kalit | Qiymat |
|---|---|
| `DEBUG` | `False` |
| `SECRET_KEY` | yangi: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `ALLOWED_HOSTS` | `<DOMAIN>` (vergul bilan bir nechta) |
| `CSRF_TRUSTED_ORIGINS` | `https://<DOMAIN>` (Django admin formasi uchun) |
| `CORS_ALLOWED_ORIGINS` | talaba sayti va admin panel manzillari, `https://...` |
| `DATABASE_URL` | `postgres://edu:<DB_PAROL>@127.0.0.1:5432/edu` |
| `CACHE_URL` | `redis://127.0.0.1:6379/1` (redis bo'lmasa `filecache:///<APP_DIR>/cache`) |
| `INTEGRATION_MODE` | `real` |
| `VERIFICATION_TEST_CODE` | BO'SH |
| `IIV_*`, `SMS_*`, `BILLING_*` | registration serveridagi `.env` bilan bir xil (BILLING ↔ INVOICE_*/SERVICE_ID) |
| `BREVO_API_KEY`, `DEFAULT_FROM_EMAIL` | Brevo kaliti, yuboruvchi manzil |
| `SITE_URL` | talaba sayti, `https://...` |
| `BACKEND_URL` | `https://<DOMAIN>` — sertifikat QR shunga olib boradi (keyin o'zgarsa PDF'larni qayta yaratish) |
| `SERVE_MEDIA` | `False` (nginx beradi). Proksi to'g'ri gunicorn'ga uzatsa — `True` va `GUNICORN_BIND=0.0.0.0:8095` |
| `SECURE_SSL_REDIRECT` | `False` — HTTP→HTTPS ni nginx/certbot qiladi |
| `SECURE_HSTS_SECONDS` | `0`; HTTPS ishlashi tekshirilgach `31536000` |

Billing webhook manzili (billing tomoniga beriladi): `https://<DOMAIN>/api/v1/payments/billing/webhook`.

## `check --deploy` ogohlantirishlari

| Kod | Ma'nosi |
|---|---|
| `integrations.E001` | `INTEGRATION_MODE=mock` — serverda ishga tushirmang |
| `integrations.W001` | `VERIFICATION_TEST_CODE` berilgan — SMS kodi doim bir xil |
| `integrations.W002` | billing sozlanmagan |
| `integrations.W003` | `BACKEND_URL` bo'sh — QR ishlamaydi |
| `integrations.W004` | `SITE_URL` bo'sh |
| `integrations.W005` | `CORS_ALLOWED_ORIGINS` bo'sh — frontend ulana olmaydi |
| `integrations.W006` | kesh locmem — limitlar har worker'da alohida |
| `integrations.W007` | SQLite |
| `security.W004`, `W008` | HSTS / SSL redirect — HTTPS nginx'da bo'lsa kutilgan |

## Eslatmalar

- `private_media/` (til sertifikatlari, sertifikat PDF) nginx'ga OCHILMAYDI — fayllar faqat API orqali.
- `media/` va `private_media/` — zaxira nusxaga (baza bilan birga).
- Statika (Unfold, Swagger) — WhiteNoise, nginx'da `/static/` kerak emas.
- Bildirishnomalar va SMS sinxron (Celery yo'q); cron'lar `flock` bilan.
- Video `media/` dan to'g'ridan-to'g'ri (nginx Range'ni qo'llaydi); himoyalangan oqim — keyin (foydalanuvchi qarori).
