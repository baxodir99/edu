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
venv/Scripts/python.exe manage.py seed_demo --reset   # namuna kontent (DEBUG=True; serverda --force)
venv/Scripts/python.exe manage.py runserver
```

Lokal `.env`: `DEBUG=True`, `INTEGRATION_MODE=mock`, `VERIFICATION_TEST_CODE=000000`,
baza — SQLite. Lokal admin: `998900000000` (parol foydalanuvchiga aytilgan, faqat lokal).
Namuna mentorlar (`seed_demo`): `998900000011–13`, parol `Mentor#2026`; namuna nomzodlar
`998901000001–06`, parol `Sinov#2026` (to'qima, faqat lokal/test).
`seed_demo` keyingi bosqichlarda kengaytiriladi (guruhlar, nomzodlar, arizalar...).

## Holat

| Bosqich | Holat |
|---|---|
| 0. Kelishuv | ✅ savollar hal qilindi (REJA.md), API shartnomasi — docs/API.md |
| 1. Asos + akkaunt | ✅ 2026-12-11 — 50 test, qamrov 94%, jonli serverda oqim tekshirildi |
| 2. Kurs kontenti | ✅ 2026-12-12 — branch `phase-2-courses`; 65 test, qamrov 97% |
| 3. Guruh + ariza | ✅ 2026-12-12 — branch `phase-3-groups`; 97 test, qamrov 96% |
| 4. To'lov | ✅ 2026-12-12 — branch `phase-4-payments`; 116 test, qamrov 97% |
| 5. O'qish mexanizmi | ⏳ keyingi |
| 6–9 | REJA.md ga qarang |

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
- Kurs sahifasi (`GET /courses/{id}`) dars mazmunini **bermaydi** — faqat reja.
  Mazmun (video, matn, namunalar) 5-bosqichda yozilganlarga alohida endpoint.
  `RatingSample.expert_level` va `Option.is_correct` hech qachon nomzodga ketmasin
  (test: `test_dars_mazmuni_va_javoblar_chiqmaydi`).
- Katalog annotatsiyalari subquery bilan (`services/catalog.py`): bir nechta
  JOIN + `Avg` qatorlarni ko'paytirib o'rtachani buzadi.
- Jonli dars vaqti/havolasi kursda emas — guruhda (3-bosqich).
- Bo'lim testi savolida aynan bitta to'g'ri variant (admin formset tekshiradi).
- Joy to'ldi = `Application.paid_at` borlar soni (`CourseGroup.paid_count`), tasdiqlanganlar emas.
- Til sertifikati `PRIVATE_MEDIA_ROOT` da — veb-server bermaydi; admin havolasi
  `/admin/files/certificate/<id>` (faqat xodim). Serverda `private_media/` nginx'ga ochilmasin.
- **Diplom va mehnat ma'lumoti (diplom.edu.uz, my.mehnat.uz) qo'shilmaydi** — foydalanuvchi
  qarori 2026-12-12: "keyinchalik so'rashsa qo'shamiz". `/applicant/profile` da `documents: []`.
- Arizani admin "Qaror" maydoni orqali o'zgartiradi (`ApplicationReviewForm`); qaror
  tanlanmasa saqlash hech narsani o'zgartirmaydi.
- `seed_demo --reset` guruh/ariza/o'qishlarni ham o'chiradi (Course PROTECT).
- To'lov belgisi FAQAT `payments.services.invoices.mark_paid()` orqali (webhook, cron, admin, mock).
  Bekor qilingan/muddati o'tgan invoice to'lansa yoki joy qolmagan bo'lsa — `needs_attention`,
  o'qishga yozilmaydi (admin pulni qaytaradi yoki qo'lda hal qiladi).
- Billing invoice muddatini bilmaydi — 30 kun bizda (`INVOICE_VALID_DAYS`); muddati o'tgan/bekor
  qilinganlar ham 30 kun davomida billing'dan tekshiriladi.
- Billing ishlamasa ariza baribir tasdiqlanadi; invoice raqamsiz qoladi, `process_payments` qayta ochadi.
- Cron: `process_payments` har 10 daqiqada (`flock` bilan) — ochish, tekshirish, muddat, guruh yopish.
- Billing sozlamalari registration `.env` dagi INVOICE_URL/LOGIN/PASSWORD/SERVICE_ID/
  INVOICE_CHECK_TOKEN/SERVICE_AUTH_TOKEN bilan bir xil (bizda `BILLING_*`). `check` → W002.
- Lokal kesh `locmem` — `runserver` qayta ishga tushsa limitlar nollanadi.

## Tarix

| Sana | Ish |
|---|---|
| 2026-12-11 | Loyiha noldan: reja (REJA.md), API shartnomasi, 1-bosqich — IIV, SMS (Kannel), CAPTCHA, ro'yxatdan o'tish, kirish, refresh/logout, parolni tiklash va o'zgartirish, /me, admin panel. Manbalar registration'dan: IIV (`users/services/personalization.py`), SMS (`certificates/services/sms.py`), SMS kod mantiqi (`users/services/sms_code.py`) |
| 2026-12-12 | Git: github.com/baxodir99/edu, `main` ga 1-bosqich (b226366). 2-bosqich (`phase-2-courses`): `apps/courses` — Mentor, Course (access group/open), Requirement, Module, Lesson (6 tur, turiga qarab `clean()`), TranscriptBlock, RatingSample (ekspert bahosi yashirin), Quiz (vaqt/chegara/urinishlar admin sozlaydi), Question/Option, Review; admin (sortable inline, darsda turiga qarab maydonlar); `GET /courses`, `GET /courses/{id}`. Tuzatildi: xato formatida Django `Http404` yiqilardi (`common/exceptions.py`) |
| 2026-12-12 | `seed_demo`: 3 kurs (Speaking, Writing — pullik; Test tuzish — tekin), 14 bo'lim, 91 dars, 168 savol; muqova/avatar Pillow bilan, audio — generatsiya qilingan ohang, video — Pexels kliplari |
| 2026-12-12 | 2-bosqich `main` ga (502da17). 3-bosqich (`phase-3-groups`): `apps/admissions` — CourseGroup, Application (bitta kursga bitta faol ariza, rad etilsa qayta), til sertifikati (private storage); `apps/learning` — Enrollment (minimal, 5-bosqichda kengayadi); admin: guruh hisoblagichlari, ariza ko'rib chiqish, ommaviy tasdiqlash; 4 endpoint (diplom/mehnat hujjatlari olib tashlandi — foydalanuvchi qarori); `seed_demo` ga guruhlar va nomzodlar |
| 2026-12-12 | Diplom/mehnat hujjatlari olib tashlandi (foydalanuvchi: hozircha kerak emas). 3-bosqich `main` ga (df25652). 4-bosqich (`phase-4-payments`): `apps/payments` — Invoice; `integrations/billing.py` (registration'dagi birdarcha shlyuzi: login/invoice-create/check); approve → invoice, reject → bekor; `mark_paid` → `paid_at` + Enrollment, joy to'lsa guruh yopiladi; muddat (30 kun); webhook; `process_payments` cron; admin (tekshirish, qayta ochish, qo'lda to'langan); `GET /payments`, `mock-pay`; seed_demo ga invoice'lar |
