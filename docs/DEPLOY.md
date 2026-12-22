# Serverga qo'yish (11. Infra)

Debian, Python 3.11, gunicorn (systemd), nginx, cron, PostgreSQL, Redis. Fayllar — [deploy/](../deploy/).
Server: papka `/home/user/Projects/edu`, foydalanuvchi `user`, gunicorn `127.0.0.1:8096`.
Domenlar: **`edu.ilmiymarkaz.uz`** — frontend (`/var/www`, alohida nginx sozlamasi), **`apiedu.ilmiymarkaz.uz`** — backend.

## Birinchi marta

```bash
# 1. Kod
cd /home/user/Projects && git clone https://github.com/baxodir99/edu.git edu && cd edu
python3 -m venv venv
venv/bin/pip install -r requirements/production.txt

# 2. Baza — PostgreSQL'ni sysadmin ochadi; ma'lumotlari .env dagi DB_* ga.
# 3. .env  (.env.example dan; quyidagi "Server .env" bo'limi)
cp .env.example .env && nano .env && chmod 600 .env
mkdir -p logs media private_media && chown -R user:user /home/user/Projects/edu

# 4. Django (user nomidan)
sudo -u user bash -c 'export DJANGO_SETTINGS_MODULE=config.settings.production
  venv/bin/python manage.py check --deploy          # E... bo'lmasin, W... — pastdagi jadval
  venv/bin/python manage.py migrate
  venv/bin/python manage.py collectstatic --noinput'
sudo -u user DJANGO_SETTINGS_MODULE=config.settings.production venv/bin/python manage.py createsuperuser

# 5. gunicorn (systemd), port 8096 (8095 — boshqa loyihada band)
cp deploy/edu.service /etc/systemd/system/edu.service
systemctl daemon-reload && systemctl enable --now edu && systemctl status edu --no-pager
curl -sI http://127.0.0.1:8096/api/docs/ | head -1   # HTTP/1.1 200 OK

# 6. nginx (HTTPS — tashqi proksida, sysadmin: apiedu.ilmiymarkaz.uz → http://192.168.200.100:80,
#    Host saqlansin, X-Forwarded-Proto: https, client_max_body_size 600M)
cp deploy/nginx.conf /etc/nginx/sites-available/edu
ln -s /etc/nginx/sites-available/edu /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
curl -sI -H 'Host: apiedu.ilmiymarkaz.uz' http://127.0.0.1/api/docs/ | head -1   # HTTP/1.1 200 OK

# 7. Cron (user nomidan) — deploy/crontab dagi qatorlar
crontab -u user deploy/crontab      # DIQQAT: user'ning eski crontab'i bo'lsa o'rniga yoziladi — unda `crontab -u user -e`
```

Shundan keyin admin `/admin/` ga kirib (yoki admin panel orqali): Sozlamalar (sertifikat imzosi, raqam oralig'i),
mentorlar (bosh sahifadagi 4 ta — `show_on_landing`), kurslar va guruhlar. `seed_demo` serverda ISHLATILMAYDI.

## Yangilash

```bash
cd /home/user/Projects/edu && sudo -u user bash deploy/deploy.sh     # pull → pip → migrate → collectstatic → check → restart
```

Frontend build `VITE_API_BASE_URL=https://apiedu.ilmiymarkaz.uz` bilan qilinadi.

## Server .env

| Kalit | Qiymat |
|---|---|
| `DEBUG` | `False` |
| `SECRET_KEY` | yangi: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `ALLOWED_HOSTS` | `apiedu.ilmiymarkaz.uz` (vergul bilan bir nechta) |
| `CSRF_TRUSTED_ORIGINS` | `https://apiedu.ilmiymarkaz.uz` (Django admin formasi uchun) |
| `CORS_ALLOWED_ORIGINS` | `https://edu.ilmiymarkaz.uz` (frontend; admin panel boshqa domenda bo'lsa vergul bilan) |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | sysadmin bergan PostgreSQL ma'lumotlari (yoki bitta `DATABASE_URL`) |
| `CACHE_URL` | `redis://127.0.0.1:6379/1` (redis bo'lmasa `filecache:///home/user/Projects/edu/cache`) |
| `INTEGRATION_MODE` | `real` |
| `VERIFICATION_TEST_CODE` | BO'SH |
| `IIV_*`, `SMS_*`, `BILLING_*` | registration serveridagi `.env` bilan bir xil: `INVOICE_URL/LOGIN/PASSWORD` → `BILLING_URL/LOGIN/PASSWORD`, `SERVICE_ID` → `BILLING_SERVICE_ID`, `INVOICE_CHECK_TOKEN` → `BILLING_CHECK_TOKEN`, `SERVICE_AUTH_TOKEN` → `BILLING_WEBHOOK_TOKEN`. Bir xil `SERVICE_ID` bo'lsa billing callback'i registration'ga ketadi — edu to'lovni 10 daqiqalik tekshiruvdan biladi; alohida SERVICE_ID ma'qul |
| `BILLING_NOTE_TEXT` | invoice izohining boshi (registration'dagi `NOTE_TEXT`), billing'da edu to'lovlarini ajratish uchun; izoh `"<matn>: <kurs> (<guruh>)"`, bo'sh — "Malaka oshirish" |
| `BREVO_API_KEY`, `DEFAULT_FROM_EMAIL` | Brevo kaliti, yuboruvchi manzil |
| `SITE_URL` | `https://edu.ilmiymarkaz.uz` |
| `BACKEND_URL` | `https://apiedu.ilmiymarkaz.uz` — sertifikat QR shunga olib boradi (keyin o'zgarsa PDF'larni qayta yaratish) |
| `SERVE_MEDIA` | `False` (nginx beradi). Proksi to'g'ri gunicorn'ga uzatsa — `True` va edu.service'da `GUNICORN_BIND=0.0.0.0:8096` |
| `SECURE_SSL_REDIRECT` | `False` — HTTP→HTTPS ni tashqi proksi qiladi |
| `SECURE_HSTS_SECONDS` | `0`; HTTPS ishlashi tekshirilgach `31536000` |

Billing webhook manzili (billing tomoniga beriladi): `https://apiedu.ilmiymarkaz.uz/api/v1/payments/billing/webhook`.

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
