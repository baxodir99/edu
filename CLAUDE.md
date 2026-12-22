# CLAUDE.md — edu backend (yangi loyiha, 2026-12-11 dan)

Bu fayl — ish xaritasi: xotira o'chsa ham shu yerdan davom ettirish uchun.
Har bir ishdan keyin "Holat" va "Tarix" yangilanadi.

**Eski `v1edu/` bilan aralashtirilmaydi** — u boshqa loyiha (eski versiya).

## Birinchi o'qiladigan fayllar

0. **`../EduFlow-backend-spec.md`** — dizayner spetsifikatsiyasi (2026-12-12). 2026-12-14 dan ish
   SHU bo'yicha, lekin foydalanuvchi qarorlari ustun (pastdagi "Spetsifikatsiyadan farqlar").
1. [REJA.md](REJA.md) — talaba yo'li, foydalanuvchi qarorlari (qoidalar), bosqichlar va sanalar.
2. [docs/API.md](docs/API.md) — frontend bilan shartnoma. Endpoint qo'shilsa/o'zgarsa — shu yerga yoziladi.
3. Frontend: `edu/front`, branch **`newD`** (repo Nurillokhon/onlineEdu — boshqa
   dasturchiniki, unga yozilmaydi). Mock funksiyalar `src/entities/*/api/requests.ts`
   da, har birining ustida kutilgan endpoint yozilgan.

## Konvensiyalar

- API: `/api/v1/...`, oxirida `/` yo'q (`APPEND_SLASH=False`), camelCase
  (`djangorestframework-camel-case`), holat kodlari snake_case, xato kodlari KATTA harf.
- Xato: `{"error": {"code", "message", "details"}}` (spets 7-bo'lim) — `apps/common/exceptions.py`.
  Biznes xatosi: `raise ApiError("kod", "matn", status_code=..., fields=..., retry_after=...)` —
  kod servisda snake_case, javobda KATTA harf; `fields` va qo'shimchalar `details` ichida.
- Biznes mantig'i `services/` da, view'lar yupqa.
- Urinishlar limiti: `apps/common/limits.py` (keshda; serverda umumiy kesh — `CACHE_URL`).
- Tashqi tizim: `apps/integrations/<nom>.py`, `is_mock()` bo'yicha mock/real.
  Real xato → `IntegrationError` / `IntegrationUnavailable` → servisda 503 `service_unavailable`.
- Foydalanuvchi: `accounts.User`, login — telefon (`998XXXXXXXXX`). Turi (`kind`): `candidate` / `staff`;
  `is_staff` turdan avtomatik. Xodimning ruxsatlari — dinamik `role` (FK `staff.Role` + `RolePermission`
  matritsasi, 2026-12-15). Talaba — `/api/v1`, xodim — admin panel `/api/admin/v1` (email kod yoki parol),
  texnik `/admin/` (Unfold).
- Admin API: `apps/backoffice/api/` — har view `StaffView` (`resource` + `actions`), ro'yxat `common.page()`,
  guruhga bog'liq ro'yxat/obyekt `self.scoped(qs, "<guruhga yo'l>")`, har o'zgartirishda
  `staff.services.audit.record()`.
- Atamalar (foydalanuvchi, 2026-12-15): hamma joyda **talaba** (kodda `candidate`) va **mentor**
  ("nomzod", "fan eksperti", "tinglovchi" — ishlatilmaydi). Faqat demo dars matnidagi "nomzod" (imtihon
  topshiruvchi ma'nosida) qoldi.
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

Server: [docs/DEPLOY.md](docs/DEPLOY.md) — gunicorn (`deploy/gunicorn.conf.py`, :8096) + systemd (`deploy/edu.service`) + nginx + cron; domenlar: `edu.ilmiymarkaz.uz` — frontend (`/var/www`, alohida),
`apiedu.ilmiymarkaz.uz` — backend; serverda `/home/user/Projects/edu`;
yangilash `bash deploy/deploy.sh`. Oldindan `check --deploy` (integrations W003–W007).

Lokal `.env`: `DEBUG=True`, `INTEGRATION_MODE=mock`, `VERIFICATION_TEST_CODE=000000`,
baza — SQLite. Lokal admin: `998900000000` (parol foydalanuvchiga aytilgan, faqat lokal).
Namuna mentorlar (`seed_demo`): `998900000011–13` / `mentor11–13@edu.test`, parol `Mentor#2026`
(admin panelga email kod — lokal `000000`); namuna talabalar
`998901000001–06`, parol `Sinov#2026` (to'qima, faqat lokal/test).
`seed_demo` keyingi bosqichlarda kengaytiriladi (guruhlar, talabalar, arizalar...).

## Holat

| Bosqich | Holat |
|---|---|
| 0. Kelishuv | ✅ savollar hal qilindi (REJA.md), API shartnomasi — docs/API.md |
| 1. Asos + akkaunt | ✅ 2026-12-11 — 50 test, qamrov 94%, jonli serverda oqim tekshirildi |
| 2. Kurs kontenti | ✅ 2026-12-12 — branch `phase-2-courses`; 65 test, qamrov 97% |
| 3. Guruh + ariza | ✅ 2026-12-12 — branch `phase-3-groups`; 97 test, qamrov 96% |
| 4. To'lov | ✅ 2026-12-12 — branch `phase-4-payments`; 116 test, qamrov 97% |
| 5. Kontent (spets bo'yicha) | ✅ 2026-12-14 — branch `phase-5-content`, `main` ga 970c416; 123 test, qamrov 98% |
| 6. Guruh va qabul | ✅ 2026-12-14 — branch `phase-6-groups`, `main` ga f859122; 142 test, qamrov 98% |
| 7a. O'qish: zanjir, material, progress | ✅ 2026-12-14 — branch `phase-7a-learning`, `main` ga 7957842; 160 test, qamrov 98% |
| 7b. Kichik test, topshiriq, bo'lim testi, qayta ko'rish sikli | ✅ 2026-12-15 — branch `phase-7b-assessment`, `main` ga 495ccce; 174 test, qamrov 98% |
| 8. Zoom qatnashuvi | 9a ichida (Zoom API yo'q — havola va qatnashuvni mentor qo'yadi) |
| 9a. Admin API: kirish, rollar + mentorlik, jurnal, bosh sahifa, arizalar, guruhlar (+Excel), talabalar (+SMS, guruh almashtirish, qo'shimcha urinish), topshiriqlar, Zoom dars + qatnashuv | ✅ 2026-12-15 — branch `phase-9a-admin-api`, `main` ga c7e7cec; 225 test, qamrov 97%. Dizayn (admin panel artifact) bo'yicha qayta ko'rildi |
| 9b. Muhokama: guruh chati (bitta guruhga bitta), mentor javobi, moderatsiya; tugab sertifikat berilgach yopiladi | ✅ 2026-12-15 — branch `phase-9b-discussions`, `main` ga 41ffdf8; 246 test, qamrov 98% |
| 9c. Admin API: kontent (kurs, bo'lim, dars, material, test banki + Excel, modul nazorati statistikasi, fayl yuklash) | ✅ 2026-12-15 — branch `phase-9c-content`, `main` ga 0e47015; 263 test, qamrov 98% |
| 9d. Admin API: foydalanuvchilar, xodimlar/rollar, to'lovlar, sozlamalar | ✅ 2026-12-15 — branch `phase-9d-admin`, `main` ga 69bd1a0; 275 test, qamrov 98%, jonli serverda tekshirildi |
| 9e. Talabalarni Excel'dan guruhga biriktirish (admin API, to'lovsiz) | ✅ 2026-12-16 — branch `phase-9e-import`, `main` ga 936a6b2; 282 test, qamrov 98%, jonli serverda tekshirildi |
| 10a. Sertifikat: qaror (admin) + tavsiya, raqamlash, PDF + QR, talaba sahifasi, ochiq tekshirish, bekor qilish | ✅ 2026-12-16 — branch `phase-10a-certificates`, `main` ga 893e47b; 295 test, qamrov 98%, jonli serverda tekshirildi |
| 10b. Yakuniy imtihon (test va/yoki namunalarni baholash, formula, urinishlar, tavsiyaga) | ✅ 2026-12-16 — branch `phase-10b-final-exam`, `main` ga 9eacce9; 309 test, qamrov 98%, jonli serverda tekshirildi |
| 10c. Bildirishnomalar (sayt + SMS/email) va profil statistikasi | ✅ 2026-12-16 — branch `phase-10c-notifications`, `main` ga bdda35c; 316 test, qamrov 98%, jonli serverda tekshirildi |
| 10d. Admin hisobotlari (kurslar/guruhlar: qabul, o'tish foizi, qatnashuv, sertifikat, tushum + Excel) | ✅ 2026-12-17 — branch `phase-10d-reports`, `main` ga eba4ab4; 320 test, `reports.py` qamrovi 100% |
| 10e. Bosh sahifa mentorlari (ochiq `GET /mentors`) + admin mentor CRUD | ✅ 2026-12-17 — branch `phase-10e-mentors`; 323 test |
| 11. Infra | ⏳ 2026-12-18 — `phase-11-infra` (`main` ga df9b9f4), `phase-11-systemd`; serverga foydalanuvchi o'zi qo'ymoqda (men bosqichma-bosqich aytaman) |

### Spetsifikatsiyadan farqlar (foydalanuvchi qarorlari, 2026-12-12…14)

- To'lov — **billing (birdarcha)**, Click/Payme emas.
- **Versiyalash yo'q** (Content/ContentRelease, linked/copy): kurs = dastur, tahrir darhol hammaga.
- **Oqim (Intake) yo'q**: kurs → guruh → talaba. Narx **kursda**; o'rinlar sonini admin kiritadi.
- Joy to'lsa qabul yopiladi, to'lamaganlar reject; admin o'rin qo'shsa — ochiladi, avval tasdiqlanganlar
  "qayta to'lov olish" bilan darhol invoice oladi (+SMS), yangilar oddiy ariza beradi.
- Dars turlari spets bo'yicha 7 ta; `discussion` dars turi yo'q (muhokama — guruh chati, 9b).
- **Jonli dars (2026-12-14, 6-bosqichda aniqlandi — oldingi "jadval/95% yozuv" qarorining o'rniga):**
  guruhda har jonli darsga bitta seans (`learning.LiveSession`), mentor yoki admin o'tkazadi va
  "O'tkazildi" bosadi → guruhdagi HAMMA uchun dars o'tilgan, qatnashmagan bo'lsa ham. Yozuv ixtiyoriy,
  ko'rish majburiy emas. Bo'limlarda sana YO'Q: 1-bo'lim guruh `starts_on` da ochiladi, keyingilari
  faqat zanjir bo'yicha (jonli dars o'tkazilmaguncha undan keyingi darslar yopiq). Zoom vaqtida havola
  hammaga ochiq (progressdan qat'i nazar). Qatnashuv faqat yoziladi (8-bosqich), zanjirni to'smaydi.
  Darslar tartibi (Zoom bo'lim boshidami/oxiridami) — admin kiritgan tartib; spets/newD bo'yicha.
- Guruhda bir nechta mentor (`CourseGroup.mentors`); kurs mentori — muallif.
- **Admin panel (2026-12-15):** alohida frontend (frontchi yozmoqda, hali push qilmagan;
  `Nurillokhon/onlineAdmin` — ESKI Akademia/v1edu uchun, bunga mos emas). Dizayn: "Ilm va Malaka — Admin
  panel" (claude.ai artifact, 26 sahifa) — u bo'yicha qilinadi, lekin foydalanuvchi qarorlari ustun:
  kontent kutubxonasi/versiyalar, oqim, 3-urinishdan keyin kursni to'xtatish, Click/Payme/qaytarish,
  diplom, SMS 2FA/taklif, OneID — YO'Q (pastdagi qarorlar qoladi).
- **Rollar va mentorlik (2026-12-15, foydalanuvchi):** "Super admin" — bosh admin. Boshqa rollar —
  adminga yordamchilar (masalan, faqat arizalarni ko'radi yoki guruhlarni nazorat qiladi); rol ruxsati
  HAMMA guruhga. **Mentor — rol emas:** admin xodimni guruhga mentor qilib biriktiradi, shu guruh unga
  ko'rinadi, baholaydi (`access.MENTOR_PERMISSIONS`). Bo'limlar dizayn menyusi bo'yicha: `applications,
  candidates, groups, live, tasks, discussions, courses, content, payments, staff, settings`. Boshlang'ich
  rollar: Super admin, Kontent menejeri, Moderator, Moliyachi (`staff/migrations/_roles.py`). Kirish: email
  kod (asosiy) + parol; access 15 daq, refresh 6 soat (uzaymaydi).
- **Muhokama (2026-12-15, foydalanuvchi):** bitta guruhga bitta chat (dars turi emas). Guruh darslari
  tugab sertifikat berilgach yozib bo'lmaydi. 9b-bosqich.
- Kurslar pullik (dizayndagi "bepul" — xato). Ariza raqami — UUID; ro'yxatda `shortId` (8 belgi).
- Bo'lim testi: urinishlar tugasa materiallar qayta, yana shuncha urinish — guruh tugaguncha.
  Qayta boshlanadi: video, matn, PDF, slaydlar; kichik test/topshiriq javoblari va jonli dars saqlanadi.
- TASK: javob yuborgani yetarli (needs_review bo'lsa ham) — zanjir mentorni kutmaydi.
- QUIZ: o'tish foizi sozlanadigan (standart 70%); past bo'lsa qayta yechadi (spetsdagi "topshirsa bo'ldi" emas).
- Avtomatik chiqarish yo'q: kurs oxirida admin "sertifikat beriladi/yo'q" belgilaydi.
- OneID, Zoom API, S3, Celery — keyinroq. Diplom/mehnat — yo'q.
- **Qilinmaydi (foydalanuvchi aniq aytguncha, 2026-12-15):** dizayndagi "Progressni tiklash" va "Kursni to'xtatish".
  "Kursni to'xtatish" newD da — `CourseSuspendedPage`: 3 marta yiqilsa kurs to'xtaydi, "keyingi sessiyaga
  o'tkazildingiz". Bizda o'rniga (2026-12-14 qarori) — sikl: materiallar qayta, yana shuncha urinish, guruh tugaguncha;
  `suspended` ("O'tolmadi") faqat guruh tugab o'tolmaganda. Frontchi bu sahifani `suspended` holatiga matnini o'zgartirib ulaydi.

Git: `origin` = github.com/baxodir99/edu (2026-12-12 da bo'sh edi), asosiy branch `main`.
Baza: hozircha SQLite (foydalanuvchi qarori, 2026-12-12); PostgreSQL keyin ochiladi.
Commit/push — faqat foydalanuvchi aytganda.

## Tuzoqlar

- IIV javobida yashash manzili yo'q → `/auth/citizen` `address: null` qaytaradi.
- IIV `ps_num` oldidagi nollarsiz kelishi mumkin — `zfill(7)` qilinadi.
- SMS gateway URL'ida login/parol bor — xato matnini logga yozmaslik (faqat turini).
- CAPTCHA bir martalik: noto'g'ri javobdan keyin ham yangisini olish kerak.
- `/auth/sms/send` (reset_password) notanish raqamga ham 200 qaytaradi — ataylab.
- Login: xodim (mentor/admin) talaba API'siga kira olmaydi — `invalid_credentials`.
- Kurs sahifasi (`GET /courses/{id}`) dars mazmunini **bermaydi** — faqat reja.
  Mazmun 7-bosqichda `.../material` orqali. `AssignmentPart.expert_level`,
  `ExamOption.is_correct`, `QuizOption.is_correct/match_key`, `QuizQuestion.answer_text`
  hech qachon javobdan oldin talabaga ketmasin (test: `test_dars_mazmuni_va_javoblar_chiqmaydi`).
- Dars materiali turiga qarab alohida jadvalda (`LessonText/Pdf/Video/Zoom/Quiz/Assignment`,
  `Slide`), `lesson.material` qaytaradi. Dars **turi yaratilgandan keyin o'zgarmaydi** (admin'da readonly).
- Matn darsi HTML'i `nh3` bilan tozalanadi (`clean_html`); admin muharriri Trix — `<p>` ni
  tanimaydi, xatboshilar `<div>…<br><br>…</div>`.
- PDF sahifalari `pypdf` bilan sanaladi (`LessonPdf.page_count`, admin'da o'zgartirilmaydi).
- Katalog annotatsiyalari subquery bilan (`services/catalog.py`): bir nechta
  JOIN + `Avg` qatorlarni ko'paytirib o'rtachani buzadi.
- Jonli dars vaqti/havolasi kursda emas — guruhda: `learning.LiveSession` (group × zoom-dars).
  Qatorlar `learning/signals.py` bilan avtomatik (guruh saqlanganda; yangi zoom-dars tugamagan
  guruhlarga). Qo'lda yaratilmaydi/o'chirilmaydi (admin'da add/delete yo'q).
- "O'tkazildi" belgisini olib tashlash mumkin, lekin 7-bosqichda ochilib ketgan darslar qayta
  qulflanmaydi.
- O'qish holati (locked/current/completed) bazada SAQLANMAYDI — har so'rovda
  `learning/services/progress.recompute()`. Bazada faqat iz: `LessonProgress` (`opened_at` — qayta
  yopilmaslik, `completed_at` — bajarilgan qoladi, video/PDF/slayd hisoblagichlari, `read_at`).
  Yangi dars turi yoki shart qo'shilsa — `is_done()` ga.
- Baholash amallari — `learning/services/assessments.py`; holat — `progress.exam_state()` (urinishlar
  tarixidan: passed / failed (guruh tugagan) / review (sikl tugagan, bo'lim qayta ko'rilmagan) /
  available / locked). Sikl raqami `ExamAttempt.cycle` da; alohida jadval yo'q.
- Sikl tugaganda `assessments.reset_module()` — faqat video/matn/PDF/slayd progressini nollaydi
  (`opened_at` qoladi). Guruh tugagach nollanmaydi.
- Vaqti o'tgan urinish Celery'siz yopiladi: `recompute()` boshida `close_overdue()` (+10 s GRACE).
- camelCase parser UUID kalitlarni buzadi ("80623e32" → "80623e_32") — `JSON_CAMEL_CASE.ignore_fields`
  da `answers`, `ratings`, `comments`. Yangi UUID-kalitli lug'at maydoni qo'shilsa — shu ro'yxatga.
- `Response(None)` bo'sh tana beradi — JSON `null` uchun `learning/api/views._maybe()`.
- `newD` vaqtni epoch ms kutadi: `deadline`, `submittedAt` (`assessments.ms()`); qolgan joylarda ISO.
- Material kiritilmagan dars zanjirni TO'SMAYDI (kontent xatosi talabani to'xtatmasin); bankda faol
  savoli yo'q bo'lim testi ham to'smaydi.
- Video: `_add_watched` — oshish real vaqt bilan cheklangan (+2 s, birinchi so'rov 15 s), ortig'i qirqiladi.
- `GET` so'rovlari ham `opened_at/completed_at` yozadi (recompute on read — spets bo'yicha).
- Qayta invoice huquqi: `Application.approved_at` (avtomatik rad etilganda ham saqlanadi) +
  `closed_reason` (`full`/`closed`/`expired`; admin rad etsa bo'sh). Faqat
  `invoices._auto_reject()` sabab yozadi. Shartlar — `applications.reinvoice_blocker()`.
- "Joy ochildi" SMS `applications.group_changed()` dan: admin guruhda o'rinni oshirsa yoki qabul
  muddatini uzaytirsa (`CourseGroupAdmin.save_model`). 9-bosqichdagi admin API ham shuni chaqirsin.
  SMS hozircha sinxron (Celery — 11-bosqich).
- Bo'lim testi savolida aynan bitta to'g'ri variant (admin formset tekshiradi). Kichik test
  savollari turiga qarab: single — 1, multi — ≥1, match — har variantda juftlik, short — variantsiz.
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
- Admin tokeni (`scope: "admin"`, `StaffRefreshToken`) talabaning `/auth/refresh` ida rad etiladi — aks holda
  6 soatlik sessiya 7 kunlikka aylanadi. Admin refresh `exp` ni ko'chirib qoldiradi (sessiya uzaymaydi).
- `User.role` endi FK (`staff.Role`); eski "rol" — `kind`. Super admin = `role.locked` YOKI `is_superuser`
  (`access.is_super`). Mentor ro'yxati (`limit_choices_to`) — `kind=staff`.
- Guruhga bog'liq so'rovlar `StaffView.scoped(qs, "<guruhga yo'l>")` orqali — bo'lim va AMAL bo'yicha:
  rolda ruxsat bo'lsa hamma guruh, faqat mentorlik bo'lsa o'z guruhlari. Yangi admin endpoint qo'shilsa —
  shunday qilish (aks holda mentor boshqa guruhni ko'radi). Boshqa guruhniki → 404 (403 emas).
- Yangi bo'lim (`Resource`) qo'shilsa: `staff/models.py` + migratsiya (choices) + kerak bo'lsa
  `access.MENTOR_PERMISSIONS`/`GROUP_RESOURCES`. Super admin ruxsatlari soni = bo'limlar × 4 (testda 44).
- Qo'shimcha urinish (`learning.ExamGrant`) sikl bo'yicha: `exam_state(..., grants)` va `assessments.grade()`
  ikkalasi ham `exam.attempts + extra` ni hisoblaydi — birini o'zgartirsang ikkinchisini ham.
- Talaba faolligi (`Enrollment.last_activity_at`, `ActivityDay`) faqat talaba so'rovlarida yoziladi
  (`progress.find_enrollment`, `assessments._my_attempt` → `activity.touch`, 5 daq kesh). `recompute()` ga
  qo'shilmasin — admin sahifani ochganda ham ishlaydi. `ActivityDay` Unfold'da yo'q (texnik hisoblagich).
- Admin Excel — `openpyxl` (requirements/base.txt).
- Admin API'da progress talaba API'si bilan bir manbadan: `backoffice/progress.snapshots()` →
  `recompute(enrollment, modules)` (kurs tuzilmasi bir marta). Har talabaga ~6 so'rov — katta guruhda kesh kerak bo'lishi mumkin.
- **Admin kirishi (2026-12-21, foydalanuvchi):** ikki bosqich — `/auth/login` (email/telefon + parol) → `EmailCode` (`user` FK,
  5 daq, 3 urinish, qayta yuborish 60 s — login qayta) → `/auth/email/verify` `{sessionId, code}` → tokenlar. Parolsiz
  `/auth/email/send` olib tashlandi (parolni chetlab o'tardi). `ADMIN_LOGIN_EMAIL_CODE=False` — kodsiz. Xodim yaratishda email
  va parol majburiy; emailsiz xodim → `403 EMAIL_NOT_SET` (Django `/admin/` ga ta'sir qilmaydi). Lokal
  `VERIFICATION_TEST_CODE` kodga ham ta'sir qiladi; Brevo kaliti bo'lmasa xat konsolga chiqadi.
- `accounts/0002` qo'lda yozilgan (RenameField role→kind + ma'lumot): avtomatik migratsiya rollarni yo'qotardi.
  `staff/0003` — 9a ning birinchi ko'rinishi qo'llangan bazani tuzatadi ("Mentor" roli → rolsiz, `students` →
  `candidates` + `tasks`); yangi bazada deyarli hech narsa qilmaydi.
- Muhokama (`apps/discussions`): `GroupChat` guruhga bitta, `services.chat.chat_of()` bilan dangasa yaratiladi.
  Xabar o'chirilmaydi — `deleted_at` (yumshoq); yashirilgan (`hidden_at`) faqat xodimga ko'rinadi. Muallif
  `PROTECT` — xabari bor foydalanuvchini o'chirib bo'lmaydi (`seed_demo --reset` avval guruhlarni o'chiradi).
  10-bosqichda guruhga sertifikat berilganda `services.chat.close(chat)` chaqirilsin.
- Chat varaqlash kursori `(created_at, pk)` bo'yicha; bir vaqtda yozilgan xabarlar tartibi UUID bo'yicha (barqaror,
  lekin yozilish tartibi emas). Testda vaqtni qo'lda qo'yish kerak (Windows'da `now()` bir xil chiqishi mumkin).
- Talaba yozish limiti `limits` keshida (`chat:<user>`, 10/daq, 200/kun); xodimga cheklov yo'q.
- **Kontent tahriri (9c) — versiyasiz, darhol hammaga.** O'quv jadvallari (`LessonProgress`, submissions,
  `ExamAnswer`, `TaskAnswer`) kontentga CASCADE — shuning uchun o'chirish/tur almashtirish faqat
  `courses/services/editor.py` va `bank.py` orqali (talaba izi bo'lsa `409 CONTENT_IN_USE`). Django admin'da
  bunday himoya YO'Q (texnik, faqat superuser). Kichik test/topshiriq/variantlar `id` bo'yicha yangilanadi
  (id saqlanadi) — o'chirib qayta yaratilmasin.
- `BaseModel` UUID PK yaratilganda darhol to'ladi: yangi obyektni `obj.pk` bilan emas, `obj._state.adding` bilan
  aniqlash.
- Fayllar (`apps/uploads`, `Media`): `POST /uploads` → materialda `mediaId`; `files.attach()` material maydonini
  o'sha faylga yo'naltiradi (nusxa yo'q). Almashtirilgan eski fayl diskda qoladi. Biriktirilmaganlari —
  `cleanup_uploads` (cron, kuniga bir marta). Serverda nginx `client_max_body_size` ≥ 500M (video).
- Admin API'da JSON `null` — `HttpResponse(b"null")` (DRF `Response(None)` bo'sh tana beradi).
- **Bloklash (9d):** `User.is_active=False` + `blocked_at`/`blocked_reason`; tokenlar `revoke_all_tokens()` bilan bekor.
  To'g'ri parol bilan kirsa `403 ACCOUNT_BLOCKED` (`authentication.services.accounts.blocked_error`), noto'g'ri
  parolda — oddiy `INVALID_CREDENTIALS` (blok holati parolsiz oshkor bo'lmasin). Oxirgi faol super admin va
  o'zini bloklash taqiqlangan (`staff/services/people.py`).
- Admin API'da JShShIR/pasport NIQOBLANGAN (`backoffice/api/people.mask_pinfl/mask_passport`); qidiruv to'liq
  JShShIR bilan ishlaydi, lekin javobga to'liq qiymat chiqmasin.
- `apps/siteconfig` — `SiteConfig` yagona qator (pk=1), `services.config.get()` 60 s keshda (`siteconfig:v1`;
  admin/`save()` keshni tozalaydi). Standart qiymatlar faqat YANGI video/kichik test/bo'lim testiga qo'yiladi
  (`editor._save_video`, `save_quiz`, `bank.save_exam`) — mavjudlari o'zgarmaydi. `live_link_before_min`
  (talaba `material` javobida `joinUrl`, 0 = doim) va `task_late_hours` (bosh sahifa) darhol amal qiladi.
  Yangi sozlama qo'shilsa: model + `config.FIELDS` + `preferences.SettingsInput`.
- `issue_tokens()` `last_login` ni yozadi (foydalanuvchilar ro'yxatida "oxirgi kirish").
- **Excel'dan talabalar (9e)** — `admissions/services/importer.py`: `parse` → `plan` (bazaga solishtirish) → `apply`
  (bitta tranzaksiya) → `notify` (tranzaksiyadan keyin, xatosi importni bekor qilmaydi). Talaba to'lovsiz:
  `Application` APPROVED + `paid_at`, invoice YO'Q (admin API `_invoice(None)` ni ko'taradi) — shuning uchun
  `paid_count` ga kiradi va joy to'lsa `close_group()` chaqiriladi. Shablonning birinchi varag'ida faqat
  sarlavha: namuna qatori u yerda bo'lsa admin unutganda namuna "talaba" yaratilib ketadi (jonli tekshiruvda
  shunday bo'ldi). SMS/email sinxron (Celery — 11); xabarda ochiq parol — mock rejimda logga chiqadi.
- **Sertifikat (10a)** — `apps/certificates`. Qaror `Enrollment.certificate_decision` da (`issued`/`denied`/bo'sh);
  `Enrollment.status` (o'qish holati, avtomatik `progress._update_status`) undan ALOHIDA — aralashtirilmasin.
  Raqam `issuing._numbers()`: max(oraliq boshi, eng katta) + 1, qayd raqami yil bo'yicha (`issued_on.year`);
  bazada UNIQUE + to'qnashsa qayta urinish (`RETRIES`). Registration'dagi 3408/1108 — "kelgan joyidan davom
  ettirish" (foydalanuvchi), edu'da Sozlamalardagi oraliq boshi shu vazifani bajaradi (standart 100000 —
  registration bilan to'qnashmasin). Sertifikat o'chirilmaydi (`PROTECT`, admin'da delete yo'q) — bekor qilinadi.
  PDF `private_media/certificates/` da (nginx'ga ochilmasin), API orqali beriladi; fon va shrift
  `certificates/assets/` (registration'dan, fon kichraytirilgan). Sozlamalar (imzo) o'zgarsa — Unfold'da
  "PDF ni qayta yaratish" amali. Ochiq tekshirish `code` (32 hex) bo'yicha, raqam bo'yicha EMAS (taxmin qilinmasin).
  QR — PDF faylga (`BACKEND_URL/api/v1/certificates/verify/{code}/pdf`); `BACKEND_URL` bo'sh bo'lsa QR'da faqat kod
  (ishlamaydi) — serverda `.env` ga albatta yozilsin. QR manzili PDF ichida: `BACKEND_URL` o'zgarsa PDF'larni qayta yaratish.
- **Yakuniy imtihon (10b)** — alohida model EMAS: `courses.Exam` ning `course` (OneToOne) to'ldirilgani (`module` bo'sh;
  CheckConstraint — bittasi). Shuning uchun bank/Excel/statistika/`ExamAttempt`/`ExamAnswer`/`ExamGrant` qayta ishlatiladi.
  `exam.module` endi `None` bo'lishi mumkin — `exam.module.xxx` yozishdan oldin `exam.is_final` ni tekshirish
  (dashboard, talaba urinishlari shunday tuzatildi); `/exams` ro'yxati `module__isnull=False`. Namunalar —
  `ExamSample` (+`SampleMedia`), baho — `learning.SampleRating`; urinishda `sample_ids` / `sample_points` / `sample_score`.
  Holat `progress.final_state()` (`snap.final`, `snap.exams` ga KIRMAYDI): sikl yo'q, `grade()` faqat bo'lim testida
  `reset_module` qiladi. Qism urinishga tushadimi — `progress.final_parts()` (faol savol/namuna bo'lmasa qism tashlanadi,
  ikkalasi bo'sh bo'lsa imtihon umuman to'smaydi). `recompute(enrollment, modules, final)` — admin `snapshots()`
  kurs tuzilmasi bilan birga yakuniy imtihonni ham bir marta oladi. `snap.final` qo'shilgani uchun soxta snapshot
  (testlarda) `final` atributiga ega bo'lsin. Rasmiy baho (`expert_level`) talabaga hech qachon chiqmaydi (natijada faqat ball).
- **Bildirishnomalar (10c)** — `apps/notifications`: `notify.create()` qatorni yozadi, SMS/email `on_commit` da sinxron
  (Celery — 11). Kanallar hodisaga qarab `models.CHANNELS` da; tashqi xato bildirishnomani bekor qilmaydi (`sms`/`email` =
  `failed`). Testda `captureOnCommitCallbacks(execute=True)` shart, `mock.patch` uning TASHQARISIDA bo'lsin (aks holda
  callback mock'dan keyin bajariladi). Hodisalar: `assessments.review_task`, `issuing.issue`, cron `send_live_reminders`
  (`LiveSession.reminded_at`; `save()` vaqt o'zgarsa uni nollaydi). Yangi hodisa qo'shilsa: `Kind` + `CHANNELS` + funksiya
  `notify.py` da. Cron serverda: `send_live_reminders` har 5 daqiqada (`flock`). Dev bazada buyruq demo guruhlarga ham
  eslatma yozadi (SMS mock — faqat log).

- **Hisobotlar (10d)** — `backoffice/api/reports.py`, alohida model yo'q. Langar — guruh `starts_on` (kogorta), hamma
  ko'rsatkich shu guruhlar bo'yicha bitta GROUP BY so'rov bilan (`_by_group`), kurs va jami Python'da yig'iladi.
  Ruxsat — `CanReport` (`candidates.view` yoki `payments.view`), resurs emas; guruhlar `visible_groups()`. Yangi
  ko'rsatkich: `COUNTERS` + `collect()` dagi manba + `figures()` + Excel `EXCEL_COLUMNS`.

- **Server (11)** — `config.settings.production`: statika WhiteNoise (nginx'da `/static/` kerak emas), `media/` nginx
  (`SERVE_MEDIA=True` bo'lsa Django — proksi nginx'ni chetlab o'tganda), `private_media/` hech qachon ochilmaydi.
  `check --deploy` dagi `integrations.W003–W007` (`deploy=True`, oddiy `check` da yo'q): BACKEND_URL, SITE_URL, CORS,
  locmem kesh, SQLite. Bir nechta gunicorn worker → `CACHE_URL` redis/filecache shart (limitlar).

## Tarix

| Sana | Ish |
|---|---|
| 2026-12-11 | Loyiha noldan: reja (REJA.md), API shartnomasi, 1-bosqich — IIV, SMS (Kannel), CAPTCHA, ro'yxatdan o'tish, kirish, refresh/logout, parolni tiklash va o'zgartirish, /me, admin panel. Manbalar registration'dan: IIV (`users/services/personalization.py`), SMS (`certificates/services/sms.py`), SMS kod mantiqi (`users/services/sms_code.py`) |
| 2026-12-12 | Git: github.com/baxodir99/edu, `main` ga 1-bosqich (b226366). 2-bosqich (`phase-2-courses`): `apps/courses` — Mentor, Course (access group/open), Requirement, Module, Lesson (6 tur, turiga qarab `clean()`), TranscriptBlock, RatingSample (ekspert bahosi yashirin), Quiz (vaqt/chegara/urinishlar admin sozlaydi), Question/Option, Review; admin (sortable inline, darsda turiga qarab maydonlar); `GET /courses`, `GET /courses/{id}`. Tuzatildi: xato formatida Django `Http404` yiqilardi (`common/exceptions.py`) |
| 2026-12-12 | `seed_demo`: 3 kurs (Speaking, Writing — pullik; Test tuzish — tekin), 14 bo'lim, 91 dars, 168 savol; muqova/avatar Pillow bilan, audio — generatsiya qilingan ohang, video — Pexels kliplari |
| 2026-12-12 | 2-bosqich `main` ga (502da17). 3-bosqich (`phase-3-groups`): `apps/admissions` — CourseGroup, Application (bitta kursga bitta faol ariza, rad etilsa qayta), til sertifikati (private storage); `apps/learning` — Enrollment (minimal, 5-bosqichda kengayadi); admin: guruh hisoblagichlari, ariza ko'rib chiqish, ommaviy tasdiqlash; 4 endpoint (diplom/mehnat hujjatlari olib tashlandi — foydalanuvchi qarori); `seed_demo` ga guruhlar va talabalar |
| 2026-12-12 | Diplom/mehnat hujjatlari olib tashlandi (foydalanuvchi: hozircha kerak emas). 3-bosqich `main` ga (df25652). 4-bosqich (`phase-4-payments`): `apps/payments` — Invoice; `integrations/billing.py` (registration'dagi birdarcha shlyuzi: login/invoice-create/check); approve → invoice, reject → bekor; `mark_paid` → `paid_at` + Enrollment, joy to'lsa guruh yopiladi; muddat (30 kun); webhook; `process_payments` cron; admin (tekshirish, qayta ochish, qo'lda to'langan); `GET /payments`, `mock-pay`; seed_demo ga invoice'lar |
| 2026-12-14 | Dizayner spetsifikatsiyasi (`../EduFlow-backend-spec.md`) o'rganildi, farqlar foydalanuvchi bilan kelishildi (yuqorida). 5-bosqich (`phase-5-content`): xato formati spets bo'yicha; 7 dars turi + materiallar (matn/PDF/slaydlar/jonli/video/kichik test/topshiriq), bo'lim testi bank (qiyinlik, faol, aralashtirish, qaytib bo'lmaslik; standart 70%/30 daq); narx guruhdan kursga; o'rinlar soni majburiy; admin (turiga qarab material, Trix muharriri); `seed_demo` 7 tur bilan (PDF/slaydlar Pillow'da) |
| 2026-12-14 | 5-bosqich `main` ga (970c416), push. 6-bosqich (`phase-6-groups`): foydalanuvchi bilan aniqlandi — guruhda bir nechta mentor; jonli dars guruhda 1 marta, mentor/admin "O'tkazildi" bosadi, qatnashmasa ham keyingisi ochiladi, yozuv ixtiyoriy; bo'lim sanalari yo'q (1-bo'lim `starts_on` da). Qilindi: `CourseGroup.mentors`, `learning.LiveSession` + signals + admin (ro'yxat amallari, sahifada "O'tkazildi"), `Application.approved_at/closed_reason`, `POST /applications/{id}/reinvoice`, `canReinvoice`, "joy ochildi" SMS admin saqlaganda; `seed_demo` ga davom etayotgan guruh (to'lgan, jonli darslar). Brauzerda tekshirildi: admin'da o'rin qo'shilsa SMS → API'da `canReinvoice` → qayta invoice, eski `cancelled` tarixda |
| 2026-12-14 | 6-bosqich `main` ga (f859122), push. 7-bosqich qarorlari: TASK — yuborsa yetarli; QUIZ — o'tish foizi (standart 70%); qayta ko'rish sikli — video/matn/PDF/slaydlar; ikkiga bo'lindi. 7a (`phase-7a-learning`): `LessonProgress`, `services/progress.py` (recompute, video himoyasi, complete, material), 5 endpoint (`/enrollments`, `…/enrollment`, `…/progress`, `…/complete`, `…/material`), admin'da o'qish sahifasida progress. Jonli serverda tekshirildi: video 9999 → 15, yopiq dars 422, jonli dars havolasi orqada qolganga ham ochiq |
| 2026-12-14 | 7a `main` ga (7957842), push. 7b (`phase-7b-assessment`): `LessonQuiz.pass_score` (70); `QuizSubmission`, `TaskSubmission`/`TaskAnswer`, `ExamAttempt`/`ExamAnswer`; `services/assessments.py`; 9 endpoint (check, submission, quizzes/…/access/attempts/attempt/result, attempts/…/answers, submit); admin: topshiriqni qabul qilish/qaytarish, test urinishlari, kichik test javoblari; `seed_demo` — davom etayotgan guruhda 1-bo'lim o'tilgan, topshiriq tekshirishga, bitta yiqilgan urinish. Jonli serverda: 10 savol, `isCorrect` yo'q, `ANSWER_LOCKED`, natija |
| 2026-12-15 | 7b `main` ga (495ccce), push. 9-bosqich qarorlari: admin panel — alohida frontend, API `/api/admin/v1`; rollar dinamik; xodim faqat biriktirilgan guruhlarni ko'radi; kirish email kod + parol, sessiya 6 soat; xodimni admin kiritadi; 9a/9b/9c; qatnashuv 9a da. 9a (`phase-9a-admin-api`): `apps/staff` (Role, RolePermission, AuditLog, EmailCode; access/auth/audit servislari), `User.role` → `kind` + FK rol (eski admin → Super admin, mentor → Mentor), `learning.Attendance`, `apps/backoffice` — 31 endpoint (kirish, me, dashboard, jurnal, arizalar, guruhlar + progress matritsasi, talabalar, topshiriq tekshiruvi, jonli dars + qatnashuv); Unfold: rollar, jurnal, qatnashuv; seed_demo — mentor emaillari, qatnashuv. Jonli serverda: mentor email kod bilan kirdi, faqat 3 guruhini ko'rdi, arizalar/guruh sozlamasi 403 |
| 2026-12-15 | Dizayn (admin panel artifact) bilan solishtirildi, foydalanuvchi qarorlari: mentor rol emas (guruhga biriktirish), rollar — adminga yordamchilar (hamma guruh), atamalar talaba/mentor, muhokama — guruh chati (9b), qolgan farqlarda oldingi qarorlar. 9a qayta: `access` (rol + mentorlik, bo'lim × amal bo'yicha kesish), bo'limlar dizayn bo'yicha (11 ta), boshlang'ich rollar (Kontent menejeri, Moderator, Moliyachi), `/students` → `/candidates`, "nomzod" → "talaba" (verbose migratsiyalar); qo'shildi: tablar sonlari, ariza `shortId`, guruh ko'rsatkichlari + ortda qolganlar + Excel, qatnashuv → "o'tkazildi", talabaga SMS / guruhni almashtirish / qo'shimcha urinish (`ExamGrant`), faollik (`last_activity_at`, `ActivityDay`), bosh sahifa (tushum, haftalik faollik, kurslar progressi, so'nggi testlar). 225 test, qamrov 97%. Jonli serverda tekshirildi |
| 2026-12-15 | 9a `main` ga (c7e7cec), push. 9b (`phase-9b-discussions`): `apps/discussions` — `GroupChat` (guruhga bitta, yopiladi), `Message` (javob, mahkamlash, yashirish, yumshoq o'chirish), `MessageReport`; talaba API (`/groups/{id}/chat`, xabarlar kursor bilan, yozish 10/daq, o'chirish, shikoyat); admin API `/discussions` (ro'yxat, javobsiz/shikoyat/yashirilgan filtrlari, mentor javobi, mahkamlash, yashirish, o'chirish — faqat rol, yopish/ochish, shikoyatlar); bosh sahifada `discussions`; Unfold: chatlar, xabarlar, shikoyatlar; seed_demo — davom etayotgan guruh chati. 246 test, qamrov 98% |
| 2026-12-15 | 9b `main` ga (41ffdf8), push. 9c (`phase-9c-content`): `apps/uploads` (`Media`, `POST /uploads`, tekshiruv: PDF sahifalari, rasm; `cleanup_uploads`); `courses/services/editor.py` (kurs, bo'lim, dars, material 5 tur, kichik test, topshiriq; tartib; talaba izi bo'lsa 409) va `bank.py` (bo'lim testi, savollar, Excel shablon/import, statistika); admin API: `/courses` (+nashr tekshiruvi `issues`), `/mentors`, `/modules`, `/lessons` (+material/quiz/assignment), `/exams` (+savollar, import, statistika). Dizayndan olinmadi: kontent kutubxonasi/versiyalar, 3-urinishdan keyin to'xtatish |
| 2026-12-15 | 9c `main` ga (0e47015), push. Frontchiga lokal server uchun `edu/backend-local` worktree (`main`). 9d (`phase-9d-admin`): `accounts.User.blocked_at/blocked_reason`, `ACCOUNT_BLOCKED`; `staff/services/people.py` (bloklash, xodim qo'shish/o'zgartirish/parol, rollar; super admin himoyasi); admin API `/users` (+eksport, profil, bloklash), `/staff`, `/roles`, `/payments` (+oy hisoboti, eksport, billing'dan tekshirish, qo'lda to'langan, "e'tibor kerak"ni hal qilish), `/settings`; `apps/siteconfig` (standart qiymatlar, Zoom havolasi vaqti, kechikish soati); Unfold: Sozlamalar. Dizayndan olinmadi: Click/Payme/qaytarish, taklif SMS/2FA |
| 2026-12-16 | 9d `main` ga (69bd1a0), push; `backend-local` migratsiya qilindi. 9e (`phase-9e-import`) — foydalanuvchi qarorlari: Django admin emas, admin API (guruh ichida); ustunlar registration profiliga o'xshash, Excel'dagidek; to'lovsiz darhol o'qiydi; bor talaba faqat qo'shiladi; o'rindan ko'p bo'lsa ham saqlanadi; yangi talabaga login/parol SMS va email (`CANDIDATE_IMPORT_SMS/EMAIL`, `SITE_URL`). Qilindi: `admissions/services/importer.py`, `GET /groups/{id}/candidates/template`, `POST /groups/{id}/candidates/import` (+`dryRun`) |
| 2026-12-16 | 9e `main` ga (936a6b2), push. 10-bosqich qarorlari: yakuniy imtihon moslashuvchan (test va/yoki namunalarni baholash), formula keyin → 10a sertifikat avval; admin belgilaydi + tizim tavsiya; PDF registration'dagidek, imzo o'rnida QR; QR manzili `.env` (yagona tekshirish sahifasi keyin); raqamlash registration mantig'i, edu'ga alohida oraliq (to'qnashmasin). 10a (`phase-10a-certificates`): `apps/certificates` (Certificate, raqamlash, PDF reportlab + qrcode, admin), `Enrollment.certificate_decision`, Sozlamalarda sertifikat maydonlari; admin API `/groups/{id}/certificates`, `/certificates` (+pdf, revoke); talaba `/certificates`, `/certificates/verify/{code}` (+pdf), enrollment'da `certificate`; seed_demo — tugagan oqim (1 berilgan, 1 berilmaydi, chat yopiq) |
| 2026-12-16 | 10a `main` ga (893e47b), push; frontchiga LAN server (`backend-local`, 192.168.0.119:8000). 10b (`phase-10b-final-exam`) — foydalanuvchi qarorlari: yakuniy imtihon test va/yoki namunalarni baholash (ikkalasi bo'lsa ikkalasidan o'tish); namuna: aniq — 1, bir pog'ona — sozlanadigan (0.5), ko'p — 0; hamma darslar va bo'lim testlaridan keyin ochiladi; urinishlar tugasa "o'tolmadi", admin qo'shimcha urinish beradi. Qilindi: `Exam.course` + qism sozlamalari, `ExamSample`/`SampleMedia`, `SampleRating`, `courses/services/final.py`; talaba `/courses/{id}/final-exam` (+attempts/attempt/result), `/attempts/{id}/ratings/{sampleId}`, enrollment'da `finalExam`; admin `/courses/{id}/final-exam`, `/exams/{id}/samples`, `/exam-samples/{id}`, statistika, qo'shimcha urinish; sertifikat tavsiyasiga; Unfold: Imtihon namunalari; seed_demo — Speaking kursida yakuniy imtihon (12 savol, 5 namuna) |
| 2026-12-16 | 10b `main` ga (9eacce9), push; `backend-local` migratsiya + server (8000 va 80 port — Mac'dagi frontchi uchun). 10c (`phase-10c-notifications`) — foydalanuvchi qarorlari: jonli dars eslatmasi (sayt + SMS), topshiriq tekshirildi (sayt + email), sertifikat berildi (sayt + SMS + email); sozlama sahifasi yo'q. Qilindi: `apps/notifications` (Notification, notify servisi, `send_live_reminders`), `LiveSession.reminded_at`, Sozlamalarda `live_reminder_min`, `.env` `NOTIFY_SMS/EMAIL`; `/me/notifications` (GET, PATCH), `/me/stats`; Unfold: Bildirishnomalar |
| 2026-12-17 | 10c `main` ga (bdda35c), push; `backend-local` migratsiya + server. 10d (`phase-10d-reports`) — foydalanuvchi: "admin hisobotlari — qil". Qilindi: `GET /reports` va `/reports/export` (Excel: Kurslar + Guruhlar) — guruh kogortasi bo'yicha arizalar, o'qish holatlari, o'tish foizi, sertifikat, qatnashuv, bo'lim testi va yakuniy imtihon, tushum; ruxsat `candidates.view` yoki `payments.view`, mentor — o'z guruhlari. ngrok CORS sarlavhasi kerak emas (front ulandi). "Kursni to'xtatish" dizayndagi ma'nosi aniqlandi (yuqorida) |
| 2026-12-17 | 10d `main` ga (eba4ab4), push; LAN serverlar qayta. 10e (`phase-10e-mentors`) — foydalanuvchi: landing uchun mentorlar API. Qilindi: `Mentor.show_on_landing` + `order` (migratsiya 0007), ochiq `GET /api/v1/mentors` (`id, name, role, bio, photo`), admin `POST /mentors`, `GET/PATCH/DELETE /mentors/{id}` (rasm `photoMediaId`, akkaunt `userId`, kursi bo'lsa 409); Unfold'da ro'yxatdan belgilash; seed_demo mentorlari bosh sahifada |
| 2026-12-18 | 10e `main` ga, push; Swagger'da mentorlar alohida `mentors` tegida (c553b1d). Frontchi LAN serveriga superuser. 11 (`phase-11-infra`): `requirements/production.txt` (gunicorn, whitenoise, redis), production sozlamalari (WhiteNoise, `SERVE_MEDIA`, SSL/HSTS .env dan), `deploy/` (gunicorn, supervisor, nginx, crontab, deploy.sh), `check --deploy` tekshiruvlari W003–W007, `docs/DEPLOY.md` |
| 2026-12-18 | `phase-11-infra` `main` ga (df9b9f4), push; serverda paketlar o'rnatildi. `phase-11-systemd` — foydalanuvchi: supervisor emas systemd; PostgreSQL'ni sysadmin ochadi → `.env` da `DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT` (yoki `DATABASE_URL`); domen `edu.ilmiymarkaz.uz`. `deploy/edu.service`, yo'llar to'ldirildi, `supervisor.conf` o'chirildi |
| 2026-12-18 | Server (192.168.200.100, Debian): 8095 boshqa loyihada band → gunicorn **8096**; 443 yo'q, domen 195.158.9.234 (tashqi proksi, sysadmin) → certbot yo'q, proksi → nginx :80 (Host saqlanadi), nginx `X-Forwarded-Proto` ni proksidan o'tkazadi (`map`) |
| 2026-12-18 | `BILLING_NOTE_TEXT` (foydalanuvchi: billing'da ajratish uchun, registration'dagi `NOTE_TEXT`) — invoice izohi `"<matn>: <kurs> (<guruh>)"`, standart "Malaka oshirish". `CERTIFICATE_VERIFY_URL` hozircha bo'sh (QR → PDF) |
| 2026-12-18 | Mock rejimda `payUrl` = `BILLING_MOCK_PAY_URL` (standart `https://edu.ilmiymarkaz.uz`) — foydalanuvchi: frontchiga lokalda to'lov tugmasi uchun; real billing bermasa `null` qoladi |
| 2026-12-21 | Admin kirishi ikki bosqichli (foydalanuvchi): parol → emailga kod → tokenlar; `staff/0004` (`EmailCode.user`), `/auth/email/send` olib tashlandi, `ADMIN_LOGIN_EMAIL_CODE`, xodimga email+parol majburiy. Tekshirildi: testsiz bo'lim (video+matn) tugashi bilan keyingi bo'lim ochiladi — `NoExamModuleTests` |
| 2026-12-21 | CORS (frontchida xato: `withCredentials` + `*`): `CORS_ALLOW_CREDENTIALS=True` hamma joyda (javobda aniq origin); lokal (`develop`) — hamma origin, server — faqat `.env` `CORS_ALLOWED_ORIGINS` |
| 2026-12-22 | Serverga: frontend `edu.ilmiymarkaz.uz` (`/var/www`, foydalanuvchi o'zi), backend `apiedu.ilmiymarkaz.uz` (:8096) — `deploy/nginx.conf` faqat backend; `.env`: `ALLOWED_HOSTS`/`CSRF`/`BACKEND_URL` → apiedu, `CORS_ALLOWED_ORIGINS`/`SITE_URL` → edu; webhook `https://apiedu.ilmiymarkaz.uz/api/v1/payments/billing/webhook` |
