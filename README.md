# Baholovchilar malaka oshirish platformasi — backend

Django 5.2 + DRF. BMBA Multilevel baholovchilari (Speaking / Writing) uchun
malaka oshirish kurslari: ro'yxatdan o'tish (IIV), guruhlar, ariza, to'lov
(invoice), o'qish, imtihonlar, sertifikat.

- Reja va qarorlar: [REJA.md](REJA.md)
- Frontend bilan API shartnomasi: [docs/API.md](docs/API.md)
- Serverga qo'yish: [docs/DEPLOY.md](docs/DEPLOY.md)
- Jonli tavsif: Swagger — `/api/docs/`
- Frontend: `edu/front`, branch `newD`

## Ishga tushirish (lokal)

```bash
py -3.12 -m venv venv
venv/Scripts/python.exe -m pip install -r requirements/develop.txt
cp .env.example .env        # lokal uchun: DEBUG=True, INTEGRATION_MODE=mock, VERIFICATION_TEST_CODE=000000
venv/Scripts/python.exe manage.py migrate
venv/Scripts/python.exe manage.py createsuperuser   # telefon: 998XXXXXXXXX
venv/Scripts/python.exe manage.py seed_demo         # namuna kontent: 3 kurs, rasmlar, testlar (faqat DEBUG=True)
venv/Scripts/python.exe manage.py runserver
```

`DATABASE_URL` bo'sh bo'lsa SQLite (`db.sqlite3`) ishlatiladi; serverda PostgreSQL.

- Admin panel: `/admin/` — telefon va parol bilan.
- Python faqat `venv/Scripts/python.exe` orqali.

## Testlar

```bash
venv/Scripts/python.exe manage.py test apps --settings=config.settings.test
venv/Scripts/python.exe -m coverage run --source=apps --omit="*/migrations/*,*/tests/*" manage.py test apps --settings=config.settings.test
venv/Scripts/python.exe -m coverage report
```

Testlarda tashqi tizimlarga so'rov ketmaydi; ma'lumotlar to'qima.

## Tuzilma

```
apps/
  common/          BaseModel, xato formati, urinishlar hisoblagichi (limits)
  integrations/    IIV, SMS (mock/real), serverdagi xavfli sozlamalar tekshiruvi
  accounts/        User (turi: talaba/xodim; xodimda dinamik rol), IIV profili, /me
  authentication/  CAPTCHA, SMS kod, ro'yxatdan o'tish, kirish, tokenlar, parolni tiklash
  staff/           rollar va ruxsatlar matritsasi, amallar jurnali, xodimning email kod / parol bilan kirishi
  backoffice/      admin panel API /api/admin/v1 (arizalar, guruhlar, talabalar, topshiriqlar, jonli dars)
  courses/         kurs, bo'lim, 6 turdagi dars, bo'lim testi savollari, mentor, sharh; katalog API
  admissions/      guruh, ariza (ixtiyoriy til sertifikati) va uni ko'rib chiqish
  learning/        o'qish: zanjir, progress, kichik test, topshiriq, bo'lim testi, jonli dars, qatnashuv
  payments/        invoice (billing), to'lov holati, muddat, guruh yopilishi; cron: process_payments
config/settings/   base, develop, production, test, unfold (admin menyusi)
```

## Tashqi tizimlar

| Tizim | Manba | Mock qoidasi |
|---|---|---|
| IIV | `imei_api.uzbmb.uz/compress` (registration bilan bir xil) | seriya `XX` — topilmadi, `ZZ` — ishlamayapti |
| SMS | UZBMB Kannel gateway (registration bilan bir xil) | SMS logga chiqadi |
| Billing (invoice) | birdarcha shlyuzi (registration bilan bir xil) | invoice raqami tasodifiy, to'lov — admin yoki `mock-pay` |
| Email | Brevo (`django-anymail`) | kalit bo'lmasa konsolga |

`INTEGRATION_MODE=mock` serverda (`DEBUG=False`) `manage.py check` da xato
beradi; `VERIFICATION_TEST_CODE` esa ogohlantiradi.

## Cron (serverda)

```
*/10 * * * * cd /srv/edu/backend && flock -n /tmp/edu_payments.lock venv/bin/python manage.py process_payments >> logs/payments.log 2>&1
```
