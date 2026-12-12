# CLAUDE.md — edu backend (yangi loyiha, 2026-12-11 dan)

Bu fayl — ish xaritasi: xotira o'chsa ham shu yerdan davom ettirish uchun.
Har bir ishdan keyin "Holat" va "Tarix" yangilanadi.

**Eski `v1edu/` bilan aralashtirilmaydi** — u boshqa loyiha (eski versiya).

## Birinchi o'qiladigan fayllar

1. [REJA.md](REJA.md) — nomzod yo'li, foydalanuvchi qarorlari (qoidalar), bosqichlar va sanalar.
2. [docs/API.md](docs/API.md) — frontend bilan shartnoma. Endpoint qo'shilsa/o'zgarsa — shu yerga yoziladi.
3. Frontend: `edu/front`, branch **`newD`** (repo Nurillokhon/onlineEdu — boshqa
   dasturchiniki, unga yozilmaydi). Mock funksiyalar `src/entities/*/api/requests.ts`
   da, har birining ustida kutilgan endpoint yozilgan.

## Konvensiyalar

- API: `/api/v1/...`, oxirida `/` yo'q (`APPEND_SLASH=False`), camelCase
  (`djangorestframework-camel-case`), holat/xato kodlari snake_case.
- Xato: `{"detail", "code", "fields"}` — `apps/common/exceptions.py`. Biznes
  xatosi: `raise ApiError("kod", "matn", status_code=..., fields=..., retry_after=...)`.
- Biznes mantig'i `services/` da, view'lar yupqa.
- Urinishlar limiti: `apps/common/limits.py` (keshda; serverda umumiy kesh — `CACHE_URL`).
- Tashqi tizim: `apps/integrations/<nom>.py`, `is_mock()` bo'yicha mock/real.
  Real xato → `IntegrationError` / `IntegrationUnavailable` → servisda 503 `service_unavailable`.
- Foydalanuvchi: `accounts.User`, login — telefon (`998XXXXXXXXX`). Rol: `candidate`,
  `mentor`, `admin`; `is_staff` roldan avtomatik. Nomzod API orqali, xodim `/admin/` orqali kiradi.
- PK: biznes obyektlari UUID (`apps.common.models.BaseModel`).
- Admin: django-unfold. **Yangi model qo'shilsa — `config/settings/unfold.py` dagi
  NAVIGATION ga ikonkasi bilan qo'shish.**
- Testlar: har app'da `tests/` (`__init__.py` shart), yordamchilar
  `apps/common/tests/helpers.py`. Faqat to'qima ma'lumot.
- Python: faqat `venv/Scripts/python.exe`.

## Buyruqlar

```bash
venv/Scripts/python.exe manage.py test apps --settings=config.settings.test
venv/Scripts/python.exe manage.py runserver
```

Lokal `.env`: `DEBUG=True`, `INTEGRATION_MODE=mock`, `VERIFICATION_TEST_CODE=000000`,
baza — SQLite. Lokal admin: `998900000000` (parol foydalanuvchiga aytilgan, faqat lokal).

## Holat

| Bosqich | Holat |
|---|---|
| 0. Kelishuv | ✅ savollar hal qilindi (REJA.md), API shartnomasi — docs/API.md |
| 1. Asos + akkaunt | ✅ 2026-12-11 — 50 test, qamrov 94%, jonli serverda oqim tekshirildi |
| 2. Kurs kontenti | ⏳ keyingi |
| 3–9 | REJA.md ga qarang |

Git: `origin` = github.com/baxodir99/edu (2026-12-12 da bo'sh edi), asosiy branch `main`.
Baza: hozircha SQLite (foydalanuvchi qarori, 2026-12-12); PostgreSQL keyin ochiladi.
Commit/push — faqat foydalanuvchi aytganda.

## Tuzoqlar

- IIV javobida yashash manzili yo'q → `/auth/citizen` `address: null` qaytaradi.
- IIV `ps_num` oldidagi nollarsiz kelishi mumkin — `zfill(7)` qilinadi.
- SMS gateway URL'ida login/parol bor — xato matnini logga yozmaslik (faqat turini).
- CAPTCHA bir martalik: noto'g'ri javobdan keyin ham yangisini olish kerak.
- `/auth/sms/send` (reset_password) notanish raqamga ham 200 qaytaradi — ataylab.
- Login: xodim (mentor/admin) nomzod API'siga kira olmaydi — `invalid_credentials`.
- Lokal kesh `locmem` — `runserver` qayta ishga tushsa limitlar nollanadi.

## Tarix

| Sana | Ish |
|---|---|
| 2026-12-11 | Loyiha noldan: reja (REJA.md), API shartnomasi, 1-bosqich — IIV, SMS (Kannel), CAPTCHA, ro'yxatdan o'tish, kirish, refresh/logout, parolni tiklash va o'zgartirish, /me, admin panel. Manbalar registration'dan: IIV (`users/services/personalization.py`), SMS (`certificates/services/sms.py`), SMS kod mantiqi (`users/services/sms_code.py`) |
