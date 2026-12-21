# API shartnomasi (frontend ↔ backend)

Frontend: `edu/front`, branch `newD`. Har bir bosqich tugaganda shu fayl
yangilanadi; to'liq va jonli tavsif — Swagger: `/api/docs/`.

## Umumiy qoidalar

| Qoida | Qanday |
|---|---|
| Manzil | `{API_BASE_URL}` = `https://<server>/api/v1`; admin panel — `https://<server>/api/admin/v1` (9a-bosqich) |
| Maydon nomlari | camelCase (`watchedSeconds`, `smsSessionId`) |
| Holat va xato kodlari | snake_case (`in_progress`, `invalid_code`) |
| Telefon | `998` + 9 raqam, faqat raqamlar: `998901234567` (frontenddagi `toApiPhone`) |
| JShShIR | 14 raqam |
| Pasport | `AA1234567` yoki `AA 1234567` — ikkalasi qabul qilinadi |
| Sana / vaqt | `YYYY-MM-DD` / ISO 8601 (`2026-12-15T18:00:00+05:00`) |
| Pul | butun son, so'mda |
| Yo'llar | oxirida `/` yo'q: `/api/v1/auth/login` |
| Avtorizatsiya | `Authorization: Bearer <access>` |

### Xato formati

Har qanday xato (4xx/5xx) bir xil ko'rinishda (EduFlow spetsifikatsiyasi, 7-bo'lim):

```json
{
  "error": {
    "code": "INVALID_CODE",
    "message": "Kod noto'g'ri.",
    "details": { "fields": { "smsCode": ["Kod noto'g'ri."] }, "attemptsLeft": 4 }
  }
}
```

- `message` — foydalanuvchiga to'g'ridan-to'g'ri ko'rsatiladigan matn (o'zbekcha).
- `code` — KATTA_HARF, frontend shart tekshirishi uchun.
- `details` — har doim obyekt (bo'sh bo'lishi mumkin):
  - `fields` — faqat forma xatolarida; kalitlar so'rovdagi maydon nomlari;
  - qo'shimchalar: `retryAfter` (soniya), `attemptsLeft` va h.k.

HTTP kodlari: 400 validatsiya, 401 kirish kerak, 403 ruxsat yo'q, 404 topilmadi,
409 holat to'qnashuvi (allaqachon bor, guruh to'la), 422 biznes qoidasi (dars yopiq,
urinishlar tugagan), 429 juda ko'p so'rov, 503 tashqi tizim javob bermadi.

Umumiy kodlar: `VALIDATION_ERROR` (400), `NOT_AUTHENTICATED` (401),
`TOKEN_NOT_VALID` (401), `PERMISSION_DENIED` (403), `NOT_FOUND` (404),
`THROTTLED` / `TOO_MANY_ATTEMPTS` (429, `details.retryAfter` bilan),
`SERVICE_UNAVAILABLE` (503).

Hujjatning qolgan qismida kodlar qisqalik uchun kichik harf bilan yozilgan bo'lishi
mumkin — javobda ular doim KATTA harfda.

### Tokenlar

- `access` — 30 daqiqa, `refresh` — 7 kun.
- `access` muddati o'tsa (401 `token_not_valid`) → `POST /auth/refresh`.
- `refresh` har ishlatilganda yangilanadi (eskisi bekor bo'ladi).

---

## 1-bosqich: akkaunt ✅ (2026-12-11)

Sinov (lokal / test server): `INTEGRATION_MODE=mock` da IIV har qanday JShShIR +
pasportga to'qima shaxs qaytaradi (seriya `XX` — topilmadi, `ZZ` — IIV
ishlamayapti); `VERIFICATION_TEST_CODE=000000` bo'lsa SMS kodi doim `000000`.

### Foydalanuvchi obyekti (`User`)

Frontenddagi `entities/user/model/types.ts` bilan bir xil:

```json
{ "id": "8f0c…", "name": "ABDULLAYEV AZIZBEK ALISHER O'G'LI", "phone": "998901234567", "email": "a@mail.uz" }
```

`name` — IIV bazasidagi F.I.Sh.; foydalanuvchi o'zgartira olmaydi.

### CAPTCHA

Hozir frontendda CAPTCHA brauzerda hisoblanadi (`useCaptcha`) — server buni
tekshira olmaydi. Endi savolni server beradi:

`GET /auth/captcha` → `200`

```json
{ "captchaId": "eyJ…", "question": "12 + 7 =" }
```

`captchaId` 5 daqiqa amal qiladi va **bir marta** ishlatiladi. Javob noto'g'ri
bo'lsa ham yangi savol olish kerak (`useCaptcha().refresh()` o'rniga shu so'rov).

CAPTCHA kerak bo'lgan so'rovlar `captchaId` + `captchaAnswer` yuboradi.
Xato kodi: `invalid_captcha` (400).

### Ro'yxatdan o'tish

Frontenddagi oqim: JShShIR + pasport → "IIV bazasidan yuklash" → telefon,
email, parol → yuborish. **Qo'shiladigan qadam: telefon raqamini SMS kod bilan
tasdiqlash** (yuborishdan oldin).

**1. IIV dan ma'lumot** — `lookupCitizenRequest`

`POST /auth/citizen` (token kerak emas)

```json
{ "pinfl": "31405920392011", "passport": "AC1234567" }
```

`200`:

```json
{ "name": "ABDULLAYEV AZIZBEK ALISHER O'G'LI", "address": null }
```

- `address` — IIV javobida yashash manzili yo'q, shuning uchun `null`.
  Frontend bu maydonni ko'rsatmasligi yoki `null` ni ko'tarishi kerak.
- Xatolar:
  - `400 citizen_not_found` — JShShIR va pasport mos emas yoki topilmadi;
  - `409 already_registered` — bu JShShIR bilan akkaunt bor (kirish sahifasiga);
  - `429 throttled` — bitta IP dan soatiga 10 tadan ko'p;
  - `503 service_unavailable` — IIV javob bermadi.

**2. SMS kod yuborish**

`POST /auth/sms/send`

```json
{ "phone": "998901234567", "purpose": "register", "captchaId": "eyJ…", "captchaAnswer": "19" }
```

`purpose`: `register` | `reset_password`.

`200`:

```json
{ "smsSessionId": "4b1e…", "expiresIn": 180, "retryAfter": 60 }
```

- Kod 6 raqamli, 3 daqiqa amal qiladi, 5 marta noto'g'ri kiritilsa yaroqsiz bo'ladi.
- Qayta yuborish — 60 soniyadan keyin (yangi CAPTCHA bilan).
- Xatolar: `409 phone_taken` (register uchun — raqam band), `429 too_many_attempts`
  (`retryAfter` bilan), `503 service_unavailable` (SMS ketmadi).
- `reset_password` da raqam bazada bo'lmasa ham javob bir xil (`200`) — SMS
  shunchaki kelmaydi. Raqam borligini bilib olishning oldi olinadi.

**3. Ro'yxatdan o'tish** — `registerRequest`

`POST /auth/register`

```json
{
  "pinfl": "31405920392011",
  "passport": "AC1234567",
  "phone": "998901234567",
  "email": "a@mail.uz",
  "password": "Parol#2026",
  "smsSessionId": "4b1e…",
  "smsCode": "123456"
}
```

`201`:

```json
{ "user": { "id": "…", "name": "…", "phone": "998901234567", "email": "a@mail.uz" },
  "access": "eyJ…", "refresh": "eyJ…" }
```

- `name` yuborilmaydi (yuborilsa e'tiborga olinmaydi) — server IIV dan oladi.
- Parol: kamida 8 belgi, bitta katta harf, bitta belgi (frontenddagi
  `passwordStrength().meetsPolicy` bilan bir xil).
- Xatolar: `400 invalid_code` (`fields.smsCode`, `attemptsLeft` — qolgan urinishlar; 0 bo'lsa yangi kod so'rash kerak), `400 validation_error`
  (`fields.password`, `fields.email`), `400 citizen_not_found`,
  `409 already_registered`, `409 phone_taken`.

### Kirish — `loginRequest`

`POST /auth/login`

```json
{ "phone": "998901234567", "password": "Parol#2026", "captchaId": "eyJ…", "captchaAnswer": "19" }
```

`200` — ro'yxatdan o'tishdagi kabi `{ user, access, refresh }`.

- Xatolar: `400 invalid_credentials` (raqam yoki parol noto'g'ri — qaysi biri
  aytilmaydi), `400 invalid_captcha`, `429 too_many_attempts` — 15 daqiqada 5 ta
  noto'g'ri urinishdan keyin (`retryAfter`).

### Token yangilash va chiqish

`POST /auth/refresh` `{ "refresh": "…" }` → `200 { "access": "…", "refresh": "…" }`

`POST /auth/logout` `{ "refresh": "…" }` → `204`

### Parolni tiklash

1. `POST /auth/sms/send` (`purpose: "reset_password"`).
2. `POST /auth/password/reset`

```json
{ "phone": "998901234567", "smsSessionId": "…", "smsCode": "123456", "newPassword": "Yangi#2026" }
```

`204`. Barcha qurilmalardagi sessiyalar yopiladi — qaytadan kirish kerak.

### Profil

| So'rov | Javob |
|---|---|
| `GET /me` | `User` |
| `PATCH /me` `{ "email": "…" }` | `User` (faqat email o'zgaradi) |
| `POST /me/password` `{ "oldPassword", "newPassword" }` | `200 { user, access, refresh }` — boshqa qurilmalardagi sessiyalar yopiladi, shu qurilma yangi tokenlarni saqlaydi. Joriy parol noto'g'ri bo'lsa `fields.oldPassword` |

`fetchProfileStats` (`GET /me/stats`) — 8-bosqichda.

---

## 2-bosqich: kurs kontenti ✅ (2026-12-12; 2026-12-14 da EduFlow spetsifikatsiyasiga moslandi)

Hozir frontendda kurslar `entities/course/model/courses.ts` dagi massivdan
olinadi. Endi ular shu ikki so'rovdan keladi. Ikkalasi ham ochiq (token kerak
emas; eskirgan token yuborilsa ham 401 bo'lmaydi). Faqat admin "saytda
ko'rinadi" deb belgilagan kurslar chiqadi.

### Katalog — `GET /courses`

Filtrlar (ixtiyoriy): `?category=Gapirish`, `?access=group|open`.

`200` — massiv (sahifalash yo'q):

```json
[{
  "id": "d0cf…",
  "title": "Gapirish ko'nikmasini baholash",
  "category": "Gapirish",
  "access": "group",
  "price": 1200000,
  "cover": "https://<server>/media/courses/covers/a.jpg",
  "level": "Malaka oshirish",
  "mentor": { "name": "…", "role": "…", "bio": "…", "photo": null },
  "hours": 36,
  "students": 0,
  "certificate": true,
  "summary": "…",
  "lessonCount": 12,
  "rating": 4.5,
  "reviewCount": 2
}]
```

- `access`: `group` — pullik, guruhga ariza va to'lov bilan (3–4-bosqich);
  `open` — tekin, talaba o'zi yoziladi. Frontenddagi `Course` turida bu maydon
  yo'q — qo'shilishi kerak.
- `price` — kurs narxi, so'mda (0 — bepul). Narx kursda (dastur yaratilganda
  belgilanadi), guruhda emas; guruh invoice'i shu narxda ochiladi.
- `certificate` — `access` dan kelib chiqadi: tekin kursda sertifikat yo'q.
- `cover`, `mentor.photo` — yuklanmagan bo'lsa `null` (frontend o'z rasmini ko'rsatadi).
- `students` — hozircha `0`; 5-bosqichda haqiqiy son.
- `rating` / `reviewCount` — frontenddagi `averageRating()` o'rniga tayyor qiymat.
  `lessonCount` — `lessonCount()` o'rniga.

### Bosh sahifa mentorlari — `GET /mentors` (ochiq, 10e)

Landingdagi "Professional mentorlar" bloki uchun. Faqat admin "bosh sahifada" belgilaganlar, `order` bo'yicha
(keyin ism). Massiv (sahifalashsiz):

```json
[{ "id": "uuid", "name": "Familiya Ism Otasining ismi", "role": "Lavozimi va ish joyi",
   "bio": "…", "photo": "https://…/media/mentors/…" }]
```

- `role` — `newD` `pages/landing/model/content.ts` dagi `Mentor.role` (lavozim); `photo` yuklanmagan bo'lsa `null`.
- Admin boshqaradi: admin panel `/api/admin/v1/mentors` (`showOnLanding`, `order`) yoki Django admin "Mentorlar".

### Kurs sahifasi — `GET /courses/{courseId}`

Katalog kartasidagi hamma maydonlar, qo'shimcha:

```json
{
  "videoUrl": "https://…/intro.mp4",
  "description": ["1-xatboshi", "2-xatboshi"],
  "outcomes": ["…"],
  "requirements": [{ "text": "Kompyuter, mikrofon", "kind": "equipment" }],
  "topics": ["CEFR", "Rubrika"],
  "reviews": [{ "id": "…", "author": "…", "rating": 5, "date": "2026-12-12", "text": "…" }],
  "curriculum": [{
    "id": "1c68…",
    "title": "Birinchi bo'lim",
    "duration": "2 soat",
    "examId": "7d11…",
    "lessons": [
      { "id": "6b98…", "number": "1.1", "type": "zoom_video", "title": "Kirish", "durationMin": 10 }
    ]
  }]
}
```

- `404 not_found` — kurs yo'q, saytda ko'rinmaydi yoki id noto'g'ri.
- `curriculum[].examId` — bo'lim testi; test kiritilmagan bo'limda `null`.
- `lessons[].type` (EduFlow spetsifikatsiyasi, 4.2): `text` | `pdf` | `slides` | `zoom`
  (jonli dars) | `zoom_video` (video dars) | `quiz` (dars ichidagi kichik test) | `task`
  (topshiriq: namunalarni baholash, uy vazifasi). `newD` dagi eski turlardan moslik:
  `video`→`zoom_video`, `reading`→`text`, `live`→`zoom`, `rating`/`homework`→`task`;
  `discussion` olib tashlandi (foydalanuvchi qarori, 2026-12-14).
- `durationMin` (dars) — taxminiy daqiqa; `duration` (bo'lim) — tayyor matn.
- **Muhim:** kurs sahifasida dars **mazmuni yo'q** — faqat reja (raqam, turi,
  nomi, davomiyligi). Video, matn, PDF, slaydlar, savollar, topshiriq qismlari —
  kursga yozilgan talabaga, dars ochiq bo'lsagina:
  `GET /courses/{courseId}/lessons/{lessonId}/material` (7-bosqich).
- Jonli dars vaqti va havolasi kursda emas, **guruhda** belgilanadi (har
  guruhning Zoom vaqti boshqa) — 3/6-bosqich.

---

## 3-bosqich: guruh va ariza ✅ (2026-12-12)

Talaba yo'li: kurs sahifasi → guruhni tanlash → ariza formasi (IIV
ma'lumotlari + ixtiyoriy til sertifikati) → yuborish → "Arizalarim".
Tekin kursda ariza yo'q — `POST /courses/{courseId}/enroll`.

### Kurs guruhlari — `GET /courses/{courseId}/groups` (ochiq)

```json
[{
  "id": "323d…", "courseId": "c04e…", "title": "Gapirish — 1-oqim",
  "startsOn": "2027-01-01", "endsOn": "2027-03-02",
  "capacity": 200, "seatsLeft": 200, "price": 1200000,
  "admissionOpensAt": "2026-12-09T09:50:00+05:00", "admissionClosesAt": "2026-12-26T09:50:00+05:00",
  "admissionOpen": true
}]
```

- `admissionOpen` — qabul sanasi ichida **va** joy bor. `false` bo'lsa tugma
  o'chiq; qachon ochilishini `admissionOpensAt` dan ko'rsatsa bo'ladi.
- `seatsLeft` — o'rinlar minus **to'laganlar** soni (tasdiqlanganlar emas).
- `price` — qulaylik uchun kurs narxi (2026-12-14 dan narx kursda turadi, guruhda emas).
- Frontendda hozir guruh tanlash sahifasi yo'q — qo'shilishi kerak.

### Ariza formasi — `GET /applicant/profile` (token)

```json
{ "pinfl": "30101990000006", "passport": "AA 1000006", "fullName": "…", "documents": [] }
```

**Diplom va mehnat ma'lumoti hozircha so'ralmaydi** (qaror, 2026-12-12):
`documents` doim bo'sh massiv. Frontenddagi hujjatlar bloki (diplom.edu.uz,
my.mehnat.uz, "Integratsiyadan olish" tugmasi) yashirilishi kerak. Keyin
kerak bo'lsa alohida qo'shiladi.

### Ariza topshirish — `POST /applications` (token)

`multipart/form-data` (sertifikat bilan) yoki JSON:

| Maydon | |
|---|---|
| `groupId` | guruh id (**`courseId` emas** — frontenddagi `SubmitApplicationPayload` o'zgaradi) |
| `languageCertificate` | fayl, ixtiyoriy (pdf, jpg, png; 5 MB gacha) |

`201` — `Application` (pastda). Xatolar:

| Kod | Holat |
|---|---|
| `400 validation_error` | `fields.languageCertificate` — fayl turi yoki hajmi |
| `404 not_found` | guruh yo'q yoki saytda emas |
| `409 admission_closed` | qabul yopiq (hali ochilmagan yoki tugagan) |
| `409 group_full` | joy qolmadi |
| `409 already_applied` | bu kursga faol ariza bor (boshqa guruhga ham) |
| `409 already_enrolled` | bu kursda o'qiyapti |

Rad etilgan arizadan keyin qayta topshirish mumkin — yangi ariza yaratiladi.

### Arizalarim — `GET /applications` (token)

```json
[{
  "id": "2997…", "courseId": "c04e…", "course": "Gapirish (speaking) ko'nikmasini baholash",
  "group": { "id": "323d…", "title": "Gapirish — 1-oqim", "startsOn": "2027-01-01", "endsOn": "2027-03-02", "price": 1200000 },
  "submittedAt": "2026-12-12", "status": "pending",
  "note": "Hujjatlaringiz ko'rib chiqilmoqda.", "languageCertificate": null, "paid": false,
  "canReinvoice": false
}]
```

- `status`: `pending` | `approved` | `rejected` (frontenddagi bilan bir xil).
- `note` — tayyor matn: rad etilganda admin yozgan sabab; tasdiqlanganda
  "To'lovni amalga oshiring" (to'lov — 4-bosqich).
- `course` — frontenddagi `Application.course` (nomi) bilan bir xil; qo'shimcha `courseId`, `group`.
- `canReinvoice` (6-bosqich) — `true` bo'lsa "Qayta to'lov olish" tugmasini ko'rsating (pastda).

### Tekin kursga yozilish — `POST /courses/{courseId}/enroll` (token)

`201 { "courseId": "…", "status": "active" }`; qayta yuborilsa `200` (o'sha yozilish).
Pullik kursga — `409 course_requires_application`.

---

## 4-bosqich: to'lov ✅ (2026-12-12)

Ariza tasdiqlanganda server billing'da (registration bilan bir xil shlyuz)
invoice ochadi. Talaba "To'lovlar" sahifasida ko'radi va `payUrl` orqali
to'laydi (yoki invoice raqami bilan istalgan to'lov ilovasida). To'langani
billing callback'i yoki har 10 daqiqadagi tekshiruv bilan aniqlanadi →
talaba guruhga yoziladi.

### To'lovlarim — `GET /payments` (token), bitta — `GET /payments/{id}`

```json
[{
  "id": "3902…", "number": "939994726770",
  "courseId": "50b3…", "course": "Gapirish (speaking) ko'nikmasini baholash",
  "group": { "id": "90ef…", "title": "Gapirish — 1-oqim", "startsOn": "2027-01-01" },
  "applicationId": "…", "amount": 1200000,
  "status": "due", "date": "2026-12-12",
  "expiresAt": "2027-01-11T10:04:00+05:00", "paidAt": null,
  "method": null, "payUrl": "https://…", "note": "Invoice № 939994726770. 11.01.2027 gacha to'lang."
}]
```

- `status`: `due` (to'lov kutilmoqda) | `paid` | `expired` (30 kun o'tdi) |
  `cancelled` (joy to'ldi / qabul yopildi / ariza rad etildi). Frontenddagi
  `PaymentStatus` ga `expired` va `cancelled` qo'shilishi kerak.
- `payUrl` — faqat `due` da; billing bermasa `null` (invoice raqami bilan to'lanadi).
  Lokal/mock serverda billing yo'q — vaqtincha `BILLING_MOCK_PAY_URL` (standart `https://edu.ilmiymarkaz.uz`),
  tugmani sinash uchun; to'lovni `mock-pay` qiladi.
- `number` `null` bo'lsa — billing'da hali ochilmagan (`note`: "Invoice tayyorlanmoqda").
- `date` — to'langan kun, aks holda yaratilgan kun. `method` — to'langanda matn.
- `note` — tayyor izoh.

Qoidalar:
- invoice **30 kun** amal qiladi; o'tsa ariza rad etiladi (`note` da sabab),
  qabul ochiq va joy bo'lsa talaba "Qayta to'lov olish" bilan yangi invoice oladi (6-bosqich);
- **joy to'ldi** (to'laganlar = o'rinlar) yoki **qabul yopildi** — to'lanmagan
  invoice'lar bekor, ko'rib chiqilmagan arizalar rad etiladi;
- to'langach: `GET /applications` da `paid: true`, guruhda `seatsLeft` kamayadi.

### Sinov uchun — `POST /payments/{id}/mock-pay` (token)

Faqat lokal / test serverda (`INTEGRATION_MODE=mock`, `DEBUG=True`): invoice'ni
to'langan qiladi. Ishchi serverda `404`.

### Billing callback — `POST /payments/billing/webhook`

Frontend uchun emas. Billing `Authorization: Bearer <BILLING_WEBHOOK_TOKEN>`
bilan `{"data": {"serial": "<invoice>", "status": "PAID"}}` yuboradi.

---

## 6-bosqich: guruh — mentorlar, jonli darslar, joy qayta ochilishi ✅ (2026-12-14)

### Qayta to'lov olish — `POST /applications/{applicationId}/reinvoice` (token)

Joy to'lgani, qabul muddati tugagani yoki to'lov muddati o'tgani uchun **avtomatik**
yopilgan, lekin ilgari **tasdiqlangan** ariza. Admin o'rin qo'shsa yoki qabul
muddatini uzaytirsa, talabaga SMS boradi ("joy ochildi"), `GET /applications` da
`canReinvoice: true` va `note` da tushuntirish chiqadi. Tugma bosilganda:

- ariza yana `approved`, yangi invoice ochiladi (`GET /payments` da `due`);
- eski bekor qilingan invoice tarixda qoladi (`cancelled`);
- admin qayta tasdiqlamaydi; joy **kim birinchi to'lasa** shuniki — joy yana to'lsa,
  to'lamaganlar yana avtomatik yopiladi.

Javob: `201` + ariza (`GET /applications` dagi shakl).

| Xato | Qachon |
|---|---|
| `404 NOT_FOUND` | ariza yo'q yoki boshqa talabaniki |
| `409 REINVOICE_NOT_ALLOWED` | admin rad etgan, hech tasdiqlanmagan, to'langan yoki allaqachon qayta olingan |
| `409 ADMISSION_CLOSED` | qabul muddati o'tgan (admin uzaytirmagan) |
| `409 GROUP_FULL` | bo'sh o'rin yo'q |
| `409 ALREADY_APPLIED` / `ALREADY_ENROLLED` | bu kursga boshqa faol arizasi bor / o'qiyapti |

Hech tasdiqlanmagan (`pending` holatida yopilgan) ariza egasi qayta ariza topshiradi
(`POST /applications`) — oddiy tartibda.

### Mentorlar va jonli darslar (hozircha faqat admin panelda)

- Guruhga bir nechta mentor biriktiriladi.
- Kursdagi har **jonli dars** (`type: zoom`) uchun guruhda bitta seans avtomatik
  yaratiladi: vaqt, Zoom havolasi, yozuv havolasi (ixtiyoriy). Admin yoki mentor
  havolani o'sha kuni qo'yadi; dars tugagach **"O'tkazildi"** bosadi.
- "O'tkazildi" — guruhdagi **hamma** uchun dars o'tilgan (qatnashgan-qatnashmaganidan
  qat'i nazar), zanjirda keyingi darslar ochiladi. Yozuvni ko'rish majburiy emas.
- Bo'limlarning sanasi yo'q: 1-bo'lim guruh boshlanish sanasida ochiladi, keyingilari
  faqat darslar zanjiri bo'yicha (7-bosqich).
- Talaba uchun havola 7-bosqichdagi `GET …/lessons/{lessonId}/material` da keladi;
  mentor/admin uchun API — 9-bosqich (`/api/admin/v1`).

---

## 7a-bosqich: o'qish — darslar zanjiri, material, progress ✅ (2026-12-14)

Darslar holatini **faqat server** hisoblaydi; frontend kelgan `status` ni chizadi.
Barcha so'rovlar token bilan. Kursda o'qimasa — `404 NOT_ENROLLED`.

### Qoidalar
- Pullik guruhda hamma narsa guruh boshlanish sanasida ochiladi (`started: false` gacha hammasi `locked`);
  tekin kursda darhol.
- Darslar **qat'iy ketma-ket**: oldingisi bajarilmaguncha keyingisi `locked`. Keyingi bo'lim — oldingi
  bo'limning hamma darsi bajarilib, bo'lim testi o'tilgach (bankda faol savol bo'lmasa test to'smaydi).
- Yopiq darsga material/progress/complete → `422 LESSON_LOCKED`.
- Bir marta ochilgan dars qayta yopilmaydi; bajarilgani bajarilgan bo'lib qoladi.
- Dars qachon bajariladi:

| `type` | Sharti | Qanday |
|---|---|---|
| `zoom_video` | `watchedSeconds ≥ requiredSeconds` (uzunlikning 95%) | `PATCH …/progress {watchedSeconds}` |
| `text` | "O'qib chiqdim" bosilgan (oxirigacha scroll — frontendda) | `POST …/complete` |
| `pdf` | `pagesViewed ≥ pageCount` | `PATCH …/progress {pagesViewed}` |
| `slides` | `slidesViewed ≥` slaydlar soni | `PATCH …/progress {slidesViewed}` |
| `zoom` | guruhda mentor/admin "O'tkazildi" bosgan — **qatnashmagan bo'lsa ham** | o'zi |
| `quiz` | natija `passScore` (standart 70%) dan past emas | `POST …/check` (7b) |
| `task` | javob yuborilgan — mentor tekshirishini **kutmaydi** | `POST …/submission` (7b) |

### Kurslarim — `GET /enrollments`; bitta kurs — `GET /courses/{courseId}/enrollment`

```json
{
  "courseId": "…", "course": "Gapirish (speaking) ko'nikmasini baholash",
  "status": "active", "started": true, "progress": 35, "nextLessonId": "…",
  "group": { "id": "…", "title": "Gapirish — 1-oqim", "startsOn": "2027-01-04", "endsOn": "2027-03-01",
             "mentors": ["Dilnoza Karimova"] },
  "lessons": [{ "lessonId": "…", "moduleId": "…", "type": "zoom_video", "status": "current",
                "watchedSeconds": 120, "videoCompleted": false, "taskDone": false,
                "pagesViewed": 0, "slidesViewed": 0 }],
  "exams": [{ "examId": "…", "moduleId": "…", "status": "locked", "attemptsUsed": 0, "bestScore": null }]
}
```

- `GET /enrollments` — massiv, kurs nomi bo'yicha; har kursdan oxirgi o'qish. Tekin kursda `group: null`.
- `lessons` — kurs tartibida (bo'lim → dars). `newD` dagi `LessonState` maydonlari + `moduleId`, `type`,
  `pagesViewed`, `slidesViewed`. `taskDone` — video bo'lmagan dars bajarilgan.
- `exams[]`: `{ examId, moduleId, status, attemptsUsed, attemptsAllowed, attemptsLeft, cycle, bestScore, inProgress }`.
  `status`: `locked` | `available` | `review` (urinishlar tugadi — materiallarni qayta ko'rish) | `passed` |
  `failed` (guruh tugadi, o'tolmadi). Faqat bankida faol savoli bor bo'limlar.
- `status` (o'qish): `active` | `completed` | `suspended` (guruh tugadi, o'tolmadi — "o'tolmadingiz").
- `nextLessonId` — ochish kerak bo'lgan dars (birinchi `current`).

### Progress — `PATCH /courses/{courseId}/lessons/{lessonId}/progress`

Video: `{ "watchedSeconds": 130, "duration": 480 }` — har 10 soniyada va pauzada. PDF: `{ "pagesViewed": 4 }`.
Slaydlar: `{ "slidesViewed": 3 }`. Javob — yangilangan `Enrollment`.

Video himoyasi (spets 5.4): qiymat faqat oshadi; bir so'rovdagi o'sish oxirgi so'rovdan beri o'tgan real
vaqtdan (+2 s) oshmaydi (birinchi so'rovda 15 s); uzunlik serverdan (`duration` e'tiborga olinmaydi).
Ortig'i jimgina qirqiladi — xato emas. 2× tezlikda ko'rilsa ham real vaqt hisoblanadi.

Xatolar: `422 WRONG_LESSON_TYPE` (bu turga progress yuborilmaydi), `400 VALIDATION_ERROR` (maydon yo'q/manfiy).

### "O'qib chiqdim" — `POST /courses/{courseId}/lessons/{lessonId}/complete`

Faqat `text`. `zoom` uchun: o'tkazilgan bo'lsa `200`, aks holda `422 LIVE_NOT_HELD`. Boshqa tur — `422 WRONG_LESSON_TYPE`.
Javob — `Enrollment`.

### Material — `GET /courses/{courseId}/lessons/{lessonId}/material`

`{ "lessonId", "type", "title", "status", "content" }`; `content` turiga qarab (kiritilmagan bo'lsa `null`):

| `type` | `content` |
|---|---|
| `text` | `{ bodyHtml, readMin }` — HTML server tomonda tozalangan |
| `pdf` | `{ url, pageCount, downloadable }` |
| `slides` | `{ slides: [{ id, image, note }] }` |
| `zoom_video` | `{ url, poster, durationSec, minWatchPct, requiredSeconds, noSeek }` |
| `zoom` | `{ durationMin, agenda, startsAt, joinUrl, held, recordingUrl }` — **guruhda yopiq bo'lsa ham ochiladi** (Zoom vaqtida hamma kiradi); `joinUrl` faqat o'tkazilguncha |
| `quiz` | `{ instructions, questionCount }` (savollar — 7b, `…/check`) |
| `task` | `{ instructions, levels[], maxFileMb, parts: [{ id, title, instruction, media: [{ kind, url }] }] }` — ekspert bahosi yo'q |

Fayllar hozircha oddiy `/media/` havolasi (imzolangan qisqa muddatli URL — 11-bosqich, S3 bilan).

---

## 7b-bosqich: kichik test, topshiriq, bo'lim testi ✅ (2026-12-14)

Kalitlari UUID bo'lgan lug'atlar (`answers`, `ratings`, `comments`) camelCase'ga aylantirilmaydi —
kalit sifatida id'ni o'zgarishsiz yuboring.

### Kichik test — `GET / POST /courses/{courseId}/lessons/{lessonId}/check`

`GET` → `{ lessonId, instructions, passScore, retake, questions, lastResult }`; savollar **javobsiz**:
`{ id, kind, text, options: [{ id, text }], keys? }` — `kind`: `single` | `multi` | `match` | `short`;
`match` da `keys` — tanlanadigan kalitlar ro'yxati; `short` da `options: []`.

`POST { "answers": { "<savolId>": <javob> } }` — **hamma** savolga javob shart (aks holda `400`):
`single` → `"optionId"`, `multi` → `["optionId", …]`, `match` → `{ "optionId": "kalit" }`, `short` → `"matn"`
(katta-kichik harf va bo'shliqlar hisobga olinmaydi).

Javob: `{ correct, total, score, passed, wrongQuestionIds, submittedAt, answerKey, enrollment }`.
- `passed` — `score ≥ passScore`. O'tolmasa qayta yechadi (cheklovsiz), dars `current` qoladi.
- `answerKey` — faqat o'tgach va admin "to'g'ri javoblarni ko'rsatish" ni yoqqan bo'lsa (aks holda `null`).
- O'tgandan keyin `retake: false` bo'lsa yangi yuborish oldingi natijani qaytaradi.
- `submittedAt` — epoch millisekund (`newD` turi bo'yicha).

### Topshiriq — `GET / POST /courses/{courseId}/lessons/{lessonId}/submission`

`POST { "ratings": { "<qismId>": "B2" }, "comments": { "<qismId>": "izoh" }, "text": "asoslash" }` —
har qismga daraja (material'dagi `levels` dan) shart. `201 { submission, enrollment }`.

`submission` (`GET` ham shu, yo'q bo'lsa `null`):
```json
{ "lessonId": "…", "status": "submitted", "ratings": {"…": "B1"}, "comments": {}, "text": "…",
  "submittedAt": 1765720000000, "expertRatings": {"…": "B2"}, "difference": {"…": -1},
  "mentorComment": "", "reviewedAt": null }
```
- `expertRatings` — yuborilgandan keyingina (materialda yo'q). `difference`: `0` — mos keldi, `-1` — bir daraja past, `+2` — ikki daraja yuqori.
- `status`: `submitted` → mentor `accepted` yoki `returned` (izoh bilan). `returned` bo'lsa qayta yuboradi;
  boshqa holatda qayta yuborish — `409 ALREADY_SUBMITTED`.
- Dars yuborilgan zahoti bajarilgan — zanjir mentorni kutmaydi. Mentor tekshiruvi hozircha admin panelda
  ("Topshiriq javoblari"), mentor API — 9-bosqich.

### Bo'lim testi (frontendda `quiz`, `quizId` = `examId`)

| So'rov | Javob |
|---|---|
| `GET /courses/{c}/quizzes/{quizId}` | `Quiz`: `{ id, kind: "exam", title, questions, timeLimit (s), passScore, attemptsAllowed, attemptsUsed, attemptsLeft, cycle, status, questionCount, noReturn }` |
| `GET …/access` | `{ allowed, reason, message }`; `reason`: `exam_locked` \| `review_required` \| `exam_passed` \| `course_ended` |
| `POST …/attempts` | `201 QuizAttempt` — ochiq urinish bo'lsa **o'sha** (vaqt qayta boshlanmaydi) |
| `GET …/attempt` | joriy urinish yoki `null` |
| `PUT /attempts/{attemptId}/answers/{questionId}` `{ optionId }` | `QuizAttempt` |
| `POST /attempts/{attemptId}/submit` | `QuizResult` (qayta bosilsa — o'sha natija) |
| `GET …/result` | oxirgi natija yoki `null` |

`QuizAttempt`: `{ id, quizId, courseId, deadline (epoch ms), submittedAt, noReturn, cycle, answers: {savolId: optionId}, questions: [{ id, text, options: [{ id, text }] }] }`.
Savollar **har urinishda bankdan tasodifiy** (`questionCount` ta), variantlar aralashtirilgan — shuning
uchun `GET …/quizzes/{id}` dagi `questions` faqat joriy urinishniki (urinish yo'q bo'lsa `[]`).

`QuizResult`: `{ quizId, correct, total, score, passed, wrongQuestionIds, attemptsLeft, reviewRequired, courseSuspended, nextLessonId, cycle, autoSubmitted }`.
To'g'ri javoblar **hech qachon** qaytarilmaydi.

Qoidalar:
- urinish topshirilganda sarflanadi; vaqt tugasa (+10 s) server o'zi yopadi (`autoSubmitted: true`);
- `noReturn` — javob berilgan savolni o'zgartirib bo'lmaydi (`409 ANSWER_LOCKED`);
- siklda `attemptsAllowed` ta urinish; tugasa (`reviewRequired: true`, status `review`) bo'limdagi video,
  matn, PDF, slaydlar **noldan** — qayta ko'rilgach yangi sikl (`cycle + 1`) va yana shuncha urinish;
  kichik test, topshiriq va jonli dars saqlanadi; darslar yopilmaydi (istalgan tartibda qayta ko'riladi);
- guruh tugagach (`endsOn` o'tdi) qayta ochilmaydi: o'tilmagan test `failed`, o'qish `suspended`,
  materiallar ochiq qoladi.

Xatolar: `422 EXAM_LOCKED` / `REVIEW_REQUIRED` / `EXAM_PASSED` / `COURSE_ENDED`, `409 ATTEMPT_CLOSED`,
`409 ANSWER_LOCKED`, `400 VALIDATION_ERROR` (variant bu savolniki emas), `404` (urinish boshqaniki).

---

## 9a-bosqich: admin panel API — kirish, rollar, arizalar, guruhlar, talabalar, topshiriqlar, Zoom darslar ✅ (2026-12-15)

Admin panel — alohida frontend (frontchi yozmoqda; dizayn — "Ilm va Malaka — Admin panel"). Django admin
(`/admin/`, Unfold) texnik zaxira bo'lib qoladi. Manzil: **`https://<server>/api/admin/v1`**. Qoidalar
talaba API'si bilan bir xil (camelCase, xato formati, oxirida `/` yo'q). Farqlari:

- ro'yxatlar spets bo'yicha: `{"items": [...], "page": 1, "limit": 25, "total": 120}`, so'rovda
  `?page=1&limit=25` (limit ≤ 100), ko'pida `q`, `sort` (`-createdAt` — kamayish); tablari bor
  ro'yxatlarda qo'shimcha `counts` (holat filtridan oldingi sonlar);
- vaqt hamma joyda ISO 8601 (talaba API'sidagi epoch ms yo'q);
- atamalar hamma joyda bir xil: **talaba** (`candidate`) va **mentor**. Admin API'da "candidate" = bitta
  o'qish (talaba + kurs + guruh); `id` — o'qish id'si (`learning.Enrollment`);
- har o'zgartirish amallar jurnaliga yoziladi (`GET /audit`).

### Rollar, mentorlik va ko'rinish

Ikki manba (foydalanuvchi qarori, 2026-12-15):

1. **Rol** — dinamik: admin rol yaratadi va ruxsatlar matritsasini belgilaydi (rollar API — 9d, `GET/POST /roles`). Rol adminga yordamchi uchun: masalan, faqat arizalarni ko'radi yoki
   guruhlarni nazorat qiladi. **Rol ruxsati hamma guruhga amal qiladi.** "Super admin" — bosh admin, hammasi.
2. **Mentorlik — rol emas.** Admin xodimni guruhga mentor qilib biriktiradi (`mentorIds`) — shu guruh unga
   ko'rinadi va u yerda: `groups.view`, `candidates.view`, `tasks.view/update`, `live.view/update`,
   `discussions.view/create/update`. Guruh sozlamasini (o'rin, sana) o'zgartirish — faqat rol bilan.
   Rolsiz xodim ham mentor bo'la oladi.

Ruxsat — `bo'lim.amal`, amallar: `view`, `create`, `update`, `delete`. Bo'limlar (dizayn menyusi bo'yicha):

| Bo'lim | Nima |
|---|---|
| `applications` | arizalar |
| `candidates` | talabalar: o'qish, progress; `update` — SMS, guruhni almashtirish, qo'shimcha urinish |
| `groups` | guruhlar (o'rin, sana, mentorlar) |
| `live` | Zoom darslar ("O'tkazildi", havola, qatnashuv) |
| `tasks` | topshiriqlarni tekshirish |
| `discussions` | muhokamalar — guruh chati (9b): ko'rish, mentor sifatida yozish (`create`), mahkamlash/yashirish/yopish/shikoyatni rad etish (`update`), o'chirish (`delete`) |
| `courses`, `content` | kurslar; bo'limlar, darslar, testlar (9c) |
| `payments`, `settings` | 9d |
| `staff` | xodimlar, rollar, jurnal |

Boshlang'ich rollar: **Super admin** (hammasi, o'zgarmaydi), **Kontent menejeri** (`courses.*`, `content.*`),
**Moderator** (arizalar, talabalar, muhokamalar — ko'rish va o'zgartirish), **Moliyachi** (`payments.view/update`,
`applications.view`). Admin ularni o'zgartirishi yoki yangisini yaratishi mumkin.

**Ko'rinish** guruhga bog'liq bo'limlarda (`groups`, `candidates`, `tasks`, `live`, `discussions`): rolda
ruxsat bor — hamma guruh; faqat mentorlik — o'z guruhlari (boshqa guruhniki → `404`); hech biri → `403
PERMISSION_DENIED`. Masalan, rolida `live.view` bor mentor hamma Zoom darsni ko'radi, lekin "O'tkazildi"ni
faqat o'z guruhida bosa oladi. Arizalar guruh bo'yicha cheklanmaydi.

### Kirish

**Ikki bosqich (2026-12-21):** email (yoki telefon) + parol → emailga 6 xonali kod → kodni tasdiqlash → tokenlar.
Parolsiz (faqat email kod) kirish yo'q — `POST /auth/email/send` olib tashlandi. Kod 5 daqiqa amal qiladi, 3 marta
noto'g'ri kiritilsa yaroqsiz; qayta yuborish — `/auth/login` ni `retryAfter` (60 s) dan keyin qayta chaqirish.
Lokal serverda xat ketmaydi (konsolga), kod doim `000000` (`VERIFICATION_TEST_CODE`). Serverda kod o'chirilgan
bo'lsa (`ADMIN_LOGIN_EMAIL_CODE=False`) `/auth/login` darhol tokenlarni beradi — frontend `codeRequired` ga qarasin.
Sessiya: access **15 daqiqa**, refresh **6 soat**
(refresh sessiyani uzaytirmaydi — 6 soatdan keyin qayta kirish). Admin tokeni talaba API'sida,
talaba tokeni admin API'da ishlamaydi.

| So'rov | Body | Javob |
|---|---|---|
| `POST /auth/login` | `{login, password}` — login: email yoki telefon | `{codeRequired: true, sessionId, email: "xo***@edu.test", expiresIn: 300, retryAfter: 60}`; kod o'chirilgan bo'lsa `{codeRequired: false, user, access, refresh}` |
| `POST /auth/email/verify` | `{sessionId, code}` | `{codeRequired: false, user, access, refresh}` |
| `POST /auth/refresh` | `{refresh}` | `{access, refresh}` (eski refresh yaroqsiz bo'ladi) |
| `POST /auth/logout` | `{refresh}` | `204` |
| `GET /me` | — | `user` |

Xatolar: `400 INVALID_CREDENTIALS` (login/parol), `403 ACCOUNT_BLOCKED`, `403 EMAIL_NOT_SET` (xodimda email yo'q —
Super admin kiritadi), `429 TOO_MANY_ATTEMPTS` (`retryAfter`), `503 SERVICE_UNAVAILABLE` (xat ketmadi),
`400 INVALID_CODE` (`attemptsLeft`).

`user`:
```json
{ "id": "…", "name": "Dilnoza Karimova", "phone": "998900000011", "email": "mentor11@edu.test",
  "role": null, "superAdmin": false,
  "permissions": ["candidates.view", "discussions.create", "discussions.update", "discussions.view",
                  "groups.view", "live.update", "live.view", "tasks.update", "tasks.view"],
  "mentorGroupIds": ["…"] }
```
`permissions` — amaldagi ruxsatlar (rol + mentorlik), menyu shundan quriladi. `mentorGroupIds` — mentor
bo'lgan guruhlar. Kod 5 daqiqa, 3 ta noto'g'ri urinish (`INVALID_CODE`, `details.attemptsLeft`), qayta
yuborish 60 soniyadan keyin (`429`, `retryAfter`). Parol: 15 daqiqada 5 ta noto'g'ri urinish → `429`.

### Bosh sahifa va jurnal

- `GET /dashboard` — ruxsat bo'yicha, ruxsati yo'q bo'lim `null`; mentorga — o'z guruhlaridan:
  - `applications {pending, awaitingPayment}`;
  - `groups {running, upcoming}`;
  - `candidates {active, completed, suspended, newThisMonth}`;
  - `courses: [{course, mentor, candidates, lessons, modules, progress}]` — kurslar bo'yicha o'rtacha
    o'zlashtirish (saqlangan progressdan, taxminiy);
  - `activity: [{date, active}]` — oxirgi 7 kun, har kuni kurs bilan ishlagan talabalar soni;
  - `exams: [{id, candidateId, candidate, course, module, moduleOrder, score, passed, attempt, attempts,
    submittedAt}]` — so'nggi 5 ta bo'lim testi natijasi;
  - `tasks {toReview, late}` (late — 48 soatdan ortiq);
  - `live {upcoming: [seans…] (7 kun), notMarked (vaqti o'tgan, "O'tkazildi" bosilmagan),
    withoutLink: [seans…] (7 kun ichida, havolasiz)}`;
  - `payments {monthTotal (so'm), monthCount, pending, needsAttention}`.
  - `discussions {unanswered, openReports}` (9b) — ochiq chatlardagi javobsiz savollar va ko'rib chiqilmagan
    shikoyatlar.
- `GET /audit?actorId=&action=&targetType=&targetId=` (`staff.view`) — `{actor, action, summary, targetType, targetId, meta, ip, createdAt}`.

### Arizalar (`applications`)

| So'rov | Izoh |
|---|---|
| `GET /applications?status=&groupId=&courseId=&paid=&q=&sort=` | `q` — F.I.Sh., telefon, JShShIR yoki `shortId`; `counts {pending, approved, rejected}` |
| `GET /applications/{id}` | + `citizen` (IIV), `invoices[]` |
| `GET /applications/{id}/certificate` | til sertifikati fayli (yo'q bo'lsa 404) |
| `POST /applications/{id}/approve` | → invoice ochiladi; ko'rib chiqilmayotgan / joy yo'q → `422 APPLICATION_NOT_ALLOWED` |
| `POST /applications/{id}/reject` `{reason}` | sabab talabaga ko'rinadi; to'langanini rad etib bo'lmaydi (422) |

Element: `{id, shortId, status, candidate {id, name, phone, pinfl}, group {id, title}, course {id, title},
createdAt, reviewedAt, reviewedBy, rejectReason, closedReason, paidAt, hasCertificate, invoice {id, number,
amount, status, expiresAt, paidAt, needsAttention} | null}`. Ariza raqami — UUID (`id`); `shortId` — uning
birinchi 8 belgisi, ro'yxatda ko'rsatish uchun.

### Guruhlar (`groups`)

| So'rov | Izoh |
|---|---|
| `GET /groups?courseId=&state=upcoming\|running\|finished&q=&sort=` | |
| `POST /groups` (`groups.create`) | `{courseId, title, startsOn, endsOn, capacity, admissionOpensAt, admissionClosesAt, isPublished, mentorIds[]}` → `201`; jonli dars seanslari avtomatik |
| `GET /groups/{id}` | |
| `PATCH /groups/{id}` (`groups.update`) | istalgan maydon; o'rin oshsa yoki qabul uzaysa — "joy ochildi" SMS, javobda `smsSent` |
| `GET /groups/{id}/candidates` (`candidates.view`) | `[{id, candidate, status, enrolledAt, completedAt, …progress}]` (pastda) |
| `GET /groups/{id}/progress?moduleId=` (`candidates.view`) | `{stats, lessons, rows}` — pastda |
| `GET /groups/{id}/progress/export?moduleId=` | shu matritsa — Excel (.xlsx) |

Guruh: `{id, title, course, startsOn, endsOn, state, capacity, admissionOpensAt, admissionClosesAt,
isPublished, admissionOpen, mentors: [{id, name, phone}], counts {pending, approved, paid, students}}`.

Progress matritsasi:
- `stats {candidates, capacity, averageProgress, tasks, tasksToReview, lagging}`;
- `lessons: [{id, title, type, moduleId, moduleOrder, order}]`;
- `rows: [{id, candidate, status, cells, exams: [examState], total, lagging}]`; katak — `{lessonId, state}`
  + kichik testda `score` (eng yaxshi bal), topshiriqda `taskStatus`, Zoom darsda `attended` (null —
  belgilanmagan).
- **Ortda qolgan** (`lagging`): guruh o'tkazib bo'lgan oxirgi jonli darsdan oldingi darslarni tugatmagan.

`examState`: `{examId, moduleId, status, attemptsUsed, attemptsAllowed, attemptsLeft, extra, cycle, bestScore,
inProgress}` (`extra` — admin bergan qo'shimcha urinishlar).

### Talabalar (`candidates`)

| So'rov | Izoh |
|---|---|
| `GET /candidates?groupId=&courseId=&status=&q=&sort=name\|enrolledAt\|lastActivityAt` | `q` — F.I.Sh., telefon, JShShIR; `counts {active, completed, suspended}` |
| `GET /candidates/{id}` | + `modules: [{id, order, title, lessons: [{id, title, type, state, openedAt, completedAt, watchedSeconds}], exam}]`, `nextLessonId` |
| `GET /candidates/{id}/tasks` | topshiriq javoblari (pastdagi element) |
| `GET /candidates/{id}/exams` | bo'lim testi urinishlari: `{id, examId, module, cycle, startedAt, deadline, submittedAt, autoSubmitted, correct, total, score, passed}` |
| `GET /candidates/{id}/quizzes` | kichik test topshirishlari: `{id, lesson, submittedAt, correct, total, score, passed, wrongQuestionIds}` |
| `GET /candidates/{id}/attendance` | `{sessionId, lesson, startsAt, heldAt, attended (null — belgilanmagan), minutes}` |
| `POST /candidates/sms` `{candidateIds[], text}` (`candidates.update`) | ≤100 ta; bir telefonga bitta SMS → `{sent, failed: [id]}` |
| `POST /candidates/{id}/move` `{groupId}` (`candidates.update`) | shu kursning tugamagan boshqa guruhiga; ariza ham o'tadi. `422 GROUP_FULL`, `GROUP_NOT_ALLOWED` |
| `POST /candidates/{id}/extra-attempt` `{examId, extra=1, reason?}` (`candidates.update`) | → `examState`. Test ochiq yoki guruh tugab "o'tolmadi" bo'lganda; aks holda `422 ATTEMPT_NOT_ALLOWED` (`details.status`) |

Element: `{id, candidate {id, name, phone, email}, course, group, status, enrolledAt, completedAt,
lastActivityAt, progress, lessonsDone, lessonsTotal, examsPassed, examsTotal, currentLesson {id, title,
moduleOrder, state}, currentExam (examState + moduleOrder) | null}`. Holat (`state`) talaba API'sidagi bilan
bir manbadan: `locked | current | completed`.

**Qo'shimcha urinish:** joriy siklga urinish qo'shadi (`attemptsAllowed = exam.attempts + extra`).
Asosiy urinishlar tugagach ham bo'lim materiallari nollanmaydi — qo'shimchasi qolgan bo'lsa test ochiq.
Guruh tugagan bo'lsa ham test qayta ochiladi. Urinishlar tugab materiallar nollangan (`review`) bo'lsa
berilmaydi — talaba qayta ko'rgach yangi sikl o'zi ochiladi.

### Topshiriq tekshiruvi (`tasks`)

| So'rov | Izoh |
|---|---|
| `GET /tasks?status=submitted&groupId=&courseId=&q=` | navbat — eng eskisi birinchi; `counts {submitted, accepted, returned}` |
| `GET /tasks/{id}` | + `text`, `levels`, `instructions`, `parts: [{id, title, instruction, media, expertLevel, level, comment, difference}]` |
| `POST /tasks/{id}/accept` `{comment?}` | `tasks.update` |
| `POST /tasks/{id}/return` `{comment}` | izoh shart; talaba qayta yuboradi |

Element: `{id, status, candidateId, candidate, group, course, lesson {id, title, moduleOrder}, submittedAt,
reviewedAt, reviewedBy, mentorComment}`. `difference`: 0 — mos, −1 — ekspertdan bir daraja past.

### Zoom darslar va qatnashuv (`live`)

| So'rov | Izoh |
|---|---|
| `GET /live-sessions?groupId=&from=YYYY-MM-DD&to=&held=` | vaqti qo'yilmaganlar oxirida |
| `GET /live-sessions/{id}` | |
| `PATCH /live-sessions/{id}` `{startsAt, joinUrl, recordingUrl}` | |
| `POST /live-sessions/{id}/held` | "O'tkazildi" — guruhda keyingi darslar ochiladi |
| `DELETE /live-sessions/{id}/held` | xato bosilgan bo'lsa; ochilgan darslar qayta yopilmaydi |
| `GET /live-sessions/{id}/attendance` | seans + `items: [{candidateId, candidate, attended (null — belgilanmagan), minutes}]` |
| `PUT /live-sessions/{id}/attendance` | `[{candidateId, attended, minutes?}]` — faqat yuborilganlar o'zgaradi; boshqa guruhniki → `422 NOT_IN_GROUP`. Dizayn bo'yicha qatnashuv saqlangach dars yakunlanadi — "O'tkazildi" avtomatik qo'yiladi |

Seans: `{id, group, lesson {id, title, moduleOrder, durationMin}, startsAt, joinUrl, recordingUrl, held,
heldAt, heldBy}`. Qatnashuv talabaning zanjirini to'smaydi (8-bosqich shu yerda).

---

## 9b-bosqich: muhokama — guruh chati ✅ (2026-12-15)

Foydalanuvchi qarori: **bitta guruhga bitta chat** (dars turi emas). Guruh talabalari va mentorlari yozadi.
Guruh darslari tugab sertifikat berilgach chat **yopiladi** — o'qish mumkin, yozib bo'lmaydi (hozircha admin
qo'lda yopadi; 10-bosqichda sertifikat berilganda avtomatik).

Qoidalar:
- xabar 1–2000 belgi (bosh-oxiridagi bo'shliqlar olib tashlanadi); javob — `replyToId` (bir daraja, iqtibos);
- talabaga: daqiqasiga 10, kuniga 200 xabar → `429 TOO_MANY_REQUESTS` (`details.retryAfter`); xodimga cheklov yo'q;
- xodim xabari `mentor: true` — "Mentor" belgisi bilan ko'rsatiladi;
- yashirilgan xabar talabalarga ko'rinmaydi (xodimlarga ko'rinadi), o'chirilgan — hech kimga; ularning
  iqtibosida `replyTo.text: null`;
- yopilgan chatga yozish/o'chirish → `422 CHAT_CLOSED`.

### Talaba — `/api/v1` (vaqt — epoch ms)

| So'rov | Javob |
|---|---|
| `GET /groups/{groupId}/chat` | `{groupId, title, closed, canWrite, pinned: [xabar…], total}` |
| `GET /groups/{groupId}/chat/messages?before=&after=&limit=50` | `{items: [xabar…] (eskidan yangiga), hasMore}` |
| `POST /groups/{groupId}/chat/messages` `{text, replyToId?}` | `201` xabar |
| `DELETE /chat/messages/{id}` | `204` — faqat o'ziniki (`403 FORBIDDEN`) |
| `POST /chat/messages/{id}/report` `{reason: spam\|offtopic\|abuse\|other, comment?}` | `201`; o'ziniki → `422 NOT_ALLOWED`, ikkinchi marta → `422 ALREADY_REPORTED` |

Guruhda o'qimasa (yoki boshqa guruh xabari) → `404 NOT_FOUND`.

Varaqlash: birinchi so'rov — oxirgi `limit` ta; yuqoriga — `before=<eng eski id>`; yangilarini so'rash —
`after=<eng yangi id>` (`hasMore: true` bo'lsa yana so'raladi). Noto'g'ri kursor → `400`.

Xabar:
```json
{"id": "uuid", "author": "ALIYEV ALI", "authorId": "uuid", "mentor": false, "mine": true,
 "text": "Savol...", "createdAt": 1765800000000, "pinned": false,
 "replyTo": {"id": "uuid", "author": "MENTOR", "mentor": true, "text": "iqtibos (140 belgi) yoki null"}}
```

### Admin — `/api/admin/v1` (`discussions`)

Ruxsat: rolda `discussions` — hamma guruh; guruh mentori — o'z guruhlari (ko'rish, yozish, mahkamlash,
yashirish, yopish, shikoyatni rad etish). O'chirish (`discussions.delete`) — faqat rol bilan.

| So'rov | Izoh |
|---|---|
| `GET /discussions?courseId=&q=&state=open\|closed&page=&limit=` | guruh chatlari, oxirgi xabari yangisi birinchi |
| `GET /discussions/{groupId}` | chat + `pinned: [xabar…]` |
| `GET /discussions/{groupId}/messages?filter=all\|unanswered\|reported\|hidden&before=&after=&limit=` | `{items, hasMore}`, yashirilganlar ham |
| `POST /discussions/{groupId}/messages` `{text, replyToId?}` | mentor sifatida yozish/javob (`create`) |
| `POST` / `DELETE /discussions/{groupId}/close` | yopish / qayta ochish (`update`) |
| `POST` / `DELETE /discussions/messages/{id}/pin` | mahkamlash / olish |
| `POST` / `DELETE /discussions/messages/{id}/hide` | yashirish (ochiq shikoyatlar "qabul qilindi") / qayta ko'rsatish |
| `DELETE /discussions/messages/{id}` | o'chirish (`delete`; ochiq shikoyatlar "qabul qilindi"), `204` |
| `GET /discussions/reports?status=open\|accepted\|rejected\|all&groupId=` | shikoyatlar (standart — ochiq) |
| `POST /discussions/reports/{id}/reject` | rad etish (xabar qoladi); ko'rib chiqilgan → `422 NOT_ALLOWED` |

Chat: `{group, course, startsOn, endsOn, closed, closedAt, closedBy, messages, unanswered, openReports,
lastMessageAt}`. **Javobsiz** — talabaning asosiy xabari (javob emas, yashirilmagan), unga xodim hali
javob yozmagan. Xabar (admin): talaba shakli (vaqt ISO) + `hidden, hiddenBy, authorPhone, answered
(talaba savoliga xodim javob berganmi; xodim xabari va javoblarda null), reports: [ochiq shikoyatlar]`.
Shikoyat: `{id, reporter, reason, comment, status, createdAt, resolvedBy, resolvedAt, group, message
{…, hidden, deleted}}`. Har amal jurnalga (`discussion.*`).

---

## 9c-bosqich: admin — kurslar, kontent, bo'lim testlari, fayl yuklash ✅ (2026-12-15)

Tuzilma: **kurs → bo'lim → dars** (dizayndagi kontent kutubxonasi, versiyalar, "biriktirish usuli" — YO'Q,
foydalanuvchi qarori). Tahrir darhol hamma guruhga tushadi, shuning uchun talaba ishlatgan narsani buzadigan
amallar taqiqlanadi: **`409 CONTENT_IN_USE`**, `details.usage` — nima ishlatilgani, masalan
`{"progress": 12, "quizSubmissions": 3, "taskSubmissions": 1, "liveHeld": 1, "examAttempts": 4}`:

- dars yoki bo'limni o'chirish, dars turini o'zgartirish — darsda talaba izi bo'lsa;
- topshiriq qismini o'chirish yoki talaba tanlagan darajani ro'yxatdan olish;
- bo'lim testini o'chirish (urinish bo'lsa), savolni o'chirish (javob berilgan yoki ochiq urinishda) — nofaol
  qiling (`active: false`), tanlangan variantni o'chirish — matnini o'zgartiring;
- kursni o'chirish — guruh yoki talaba bo'lsa (nashrdan oling).

Ruxsat: `courses` — kurs ro'yxati, ma'lumotlari, nashr, mentorlar; `content` — bo'lim, dars, material, testlar.
Mentor (rolsiz) bu bo'limlarni ko'rmaydi. Admin javobida to'g'ri javoblar va ekspert bahosi BOR.

### Fayl yuklash

`POST /uploads` (multipart: `file`, `kind`) → `{id, kind, fileName, size, url, pageCount, width, height}`
(`201`). Ruxsat: `content` yoki `courses` da yaratish/o'zgartirish. Keyin materialda `mediaId` bilan
biriktiriladi; 24 soat ichida biriktirilmagan fayl o'chadi (`cleanup_uploads` cron).

| `kind` | Formatlar | Chegara | Tekshiruv |
|---|---|---|---|
| `pdf` | pdf | 50 MB | sahifalar sanaladi, buzilgani rad |
| `image` | jpg, jpeg, png, webp | 10 MB | rasm ochiladi, o'lchami |
| `video` | mp4, webm | 500 MB | — (uzunligini admin kiritadi) |
| `audio` | mp3, m4a, ogg, wav, webm | 50 MB | — |
| `file` | pdf, zip, docx, doc, txt | 100 MB | — |

Xato → `400 VALIDATION_ERROR`, `details.fields.file` (yoki `kind`).

### Kurslar (`courses`)

| So'rov | Izoh |
|---|---|
| `GET /courses?status=published\|draft&category=&q=&sort=title\|createdAt\|candidates` | `counts {all, published, draft}`, `categories` |
| `POST /courses` | yangi (qoralama) — `{title, category, mentorId, summary, access?, level?, hours?, price?, description?, outcomes[], topics[], requirements[{text, kind: knowledge\|equipment}], coverMediaId?, introVideoMediaId?, introVideoUrl?, order?}` |
| `GET /courses/{id}` | ma'lumotlar + `modulesTree` + `issues` |
| `PATCH /courses/{id}` | qisman; ro'yxatlar berilsa to'liq almashtiriladi; `coverMediaId: null` — muqovani olib tashlash |
| `DELETE /courses/{id}` | guruh/talaba bo'lmasa |
| `POST /courses/{id}/publish` | nashr; `error` darajali muammo bo'lsa `422 NOT_READY`, `details.issues` |
| `DELETE /courses/{id}/publish` | nashrdan olish (saytda ko'rinmaydi) |
| `GET /mentors` | `{items: [{id, name, position, bio, photo, userId, showOnLanding, order, courses}]}` — tartib: `order`, ism |
| `POST /mentors` | `{name, position?, bio?, photoMediaId?, showOnLanding?, order?, userId?}` → `201` (10e) |
| `GET/PATCH/DELETE /mentors/{id}` | PATCH — faqat yuborilgan maydonlar; `photoMediaId: null` — rasmni olib tashlash; `userId` — xodim akkaunti (bitta xodim — bitta mentor); kursi bor mentor o'chirilmaydi → `409 CONTENT_IN_USE` (`details.usage.courses`) |

Ro'yxat elementi: `{id, title, category, access, level, mentor {id, name, position, photo, userId}, hours, price,
published, cover, modules, lessons, candidates, groups, averageProgress, order, updatedAt}`.
`modulesTree`: `[{id, order, title, durationLabel, lessons: [{id, order, title, type, durationMin, hasMaterial}],
exam: {id, questionCount, attempts, passScore, timeLimitMin, bank, bankActive} | null}]`.
`issues` ("Ko'rib chiqish"): `[{level: error|warning, code, message, moduleId?, lessonId?, examId?}]` —
`no_lessons`, `no_summary` (error); `no_cover`, `empty_module`, `no_material`, `small_bank` (faol savollar
urinishdagi savollar sonidan kam) — warning.

### Bo'limlar va darslar (`content`)

| So'rov | Izoh |
|---|---|
| `POST /courses/{id}/modules` `{title, durationLabel?}` | oxiriga |
| `PUT /courses/{id}/modules/order` `{ids: [...]}` | HAMMA bo'limlar yangi tartibda (aks holda `400`) |
| `PATCH /modules/{id}` · `DELETE /modules/{id}` | |
| `POST /modules/{id}/lessons` `{title, type, durationMin?}` | bo'lim oxiriga; material keyin |
| `PUT /modules/{id}/lessons/order` `{ids}` | |
| `GET /lessons/{id}` | `{id, moduleId, courseId, order, title, type, durationMin, hasMaterial, material, usage}` |
| `PATCH /lessons/{id}` `{title?, durationMin?, type?, moduleId?}` | tur o'zgarsa material o'chadi (`materialReset: true`); `moduleId` — shu kurs ichida ko'chirish (oxiriga) |
| `DELETE /lessons/{id}` | |
| `PUT /lessons/{id}/material` | matn, PDF, slaydlar, jonli dars, video (pastda) |
| `PUT /lessons/{id}/quiz` | kichik test |
| `PUT /lessons/{id}/assignment` | topshiriq |

Boshqa turdagi darsga material yuborilsa → `422 WRONG_TYPE`. `material` (GET) shakli PUT bilan bir xil,
fayllar o'rnida URL (`url`, `image`, `file`, `poster`).

```jsonc
// text
{ "bodyHtml": "<p>…</p>", "readMin": 15 }              // HTML tozalanadi (script, on* — olib tashlanadi)
// pdf  → javobda {url, fileName, pageCount, downloadable}
{ "mediaId": "uuid", "downloadable": false }          // mediaId birinchi marta majburiy
// slides — to'liq ro'yxat; `id` — mavjud slayd (rasmi qoladi), yangi slaydga mediaId
{ "slides": [{ "id": "uuid" , "note": "Kirish" }, { "mediaId": "uuid", "note": "" }] }
// zoom — kurs darajasida; vaqt/havola guruhda (`/live-sessions`)
{ "durationMin": 90, "agenda": "Reja" }
// zoom_video
{ "source": "upload|url", "mediaId": "uuid", "url": "https://…", "posterMediaId": "uuid|null",
  "durationSec": 600, "minWatchPct": 95, "noSeek": true }
```

Kichik test (`PUT /lessons/{id}/quiz`) — savollar TO'LIQ ro'yxat; `id` bilan kelgani yangilanadi (id saqlanadi —
talabalarning oldingi javoblari buzilmaydi), kelmagani o'chadi:

```jsonc
{ "instructions": "…", "passScore": 70, "showAnswers": true, "retake": false,
  "questions": [
    { "id": "uuid?", "kind": "single|multi|match|short", "text": "…", "explain": "…", "answerText": "(short)",
      "options": [{ "id": "uuid?", "text": "…", "isCorrect": true, "matchKey": "(match)" }] } ] }
```

Qoidalar: single — 2+ variant, aynan 1 to'g'ri; multi — kamida 1 to'g'ri; match — har variantda `matchKey`;
short — variantsiz, `answerText` majburiy.

Topshiriq (`PUT /lessons/{id}/assignment`):

```jsonc
{ "instructions": "…", "levels": ["A2", "B1", "B2", "C1"], "needsReview": false, "maxFileMb": 500,
  "parts": [{ "id": "uuid?", "title": "Namuna 1", "instruction": "…", "expertLevel": "B2",
              "media": [{ "id": "uuid?" }, { "mediaId": "uuid" }] }] }   // audio/video/image/file
```

`expertLevel` — `levels` dan biri (talabaga javob yubormaguncha ko'rinmaydi). Fayl `maxFileMb` dan katta → `400`.

### Modul nazorati — bo'lim testlari (`content`)

| So'rov | Izoh |
|---|---|
| `GET /exams?courseId=` | `[test + candidates, passRate]` |
| `GET /modules/{id}/exam` | test yoki `null` |
| `PUT /modules/{id}/exam` | yaratish (`201`) yoki sozlash: `{title?, questionCount, timeLimitMin, attempts, passScore, shuffleQuestions, shuffleOptions, noReturn}` |
| `DELETE /modules/{id}/exam` | urinish bo'lmasa |
| `GET /exams/{id}?groupId=` | test + `stats {candidates, attempts, passed, passRate, averageScore, hardest: [{questionId, order, text, correctPct, answers}]}` |
| `GET /exams/{id}/questions?q=&difficulty=easy\|medium\|hard&active=true\|false` | bank: `{id, order, text, difficulty, active, correctAnswer, correctPct, answers, options[{id, text, isCorrect}]}` |
| `POST /exams/{id}/questions` `{text, difficulty?, active?, options[{text, isCorrect}]}` | 2+ variant, aynan 1 to'g'ri |
| `PATCH /exam-questions/{id}` | qisman; `options` — to'liq ro'yxat (`id` bilan) |
| `DELETE /exam-questions/{id}` | |
| `GET /exams/{id}/questions/template` | Excel shablon |
| `POST /exams/{id}/questions/import?dryRun=true` (multipart `file`) | `{created, valid}`; xato qator bo'lsa HECH NARSA saqlanmaydi: `400 VALIDATION_ERROR`, `details.rows: [{row, message}]` |

Excel ustunlari: `Savol | A | B | C | D | E | F | To'g'ri javob (harf) | Qiyinlik (oson/o'rta/qiyin)`, 1-qator
sarlavha. Dizayndagi "3-urinishdan keyin kursni to'xtatish" yo'q: urinishlar tugasa bo'lim qayta ko'riladi va
yana shuncha urinish (7b qarori).

---

## 9d-bosqich: admin — foydalanuvchilar, xodimlar va rollar, to'lovlar, sozlamalar ✅ (2026-12-15)

Ruxsat: `staff` — foydalanuvchilar, xodimlar, rollar; `payments` — to'lovlar; `settings` — sozlamalar.
Xodimni admin o'zi qo'shadi (taklif SMS yo'q); xodim parol + email kod bilan kiradi.

### Foydalanuvchilar (`staff`) — talabalar va xodimlar bir ro'yxatda

| So'rov | Izoh |
|---|---|
| `GET /users?kind=candidate\|staff&roleId=&status=active\|blocked&q=&sort=name\|createdAt\|lastLogin&page=&limit=` | `counts {all, candidates, staff, blocked}`; `q` — ism, telefon, email yoki TO'LIQ JShShIR |
| `GET /users/export` (o'sha filtrlar) | Excel |
| `GET /users/{id}` | qator + `citizen`, `mentorGroupList`, `enrollmentList`, `permissions`, `recentActions` (so'nggi 10 amal) |
| `POST /users/{id}/block` `{reason}` | bloklash — barcha sessiyalari darhol bekor |
| `DELETE /users/{id}/block` | blokdan chiqarish |

Qator: `{id, name, phone, email, kind, role {id, name, locked} | null, superAdmin, active, blockedAt, blockedReason,
pinfl, mentorGroups, enrollments, lastLogin, createdAt}`. **Shaxsiy ma'lumot niqoblangan**: `pinfl`
`"3•••••••••••21"`, `citizen.passport` `"AD •••••63"` (to'liq qiymat API'dan chiqmaydi).
`citizen`: `{lastName, firstName, middleName, birthDate, pinfl, passport, verifiedAt, source: "IIV"} | null`.

Bloklangan foydalanuvchi to'g'ri parol bilan kirsa — `403 ACCOUNT_BLOCKED` ("Akkauntingiz bloklangan…"), talaba
`/api/v1/auth/login` da ham, xodim `/auth/login` da ham; parol noto'g'ri bo'lsa — odatdagi `INVALID_CREDENTIALS`.

Cheklovlar (`422 NOT_ALLOWED`): o'zini bloklash; oxirgi faol super adminni bloklash yoki rolini olish.
Super adminni faqat super admin bloklaydi/o'zgartiradi (`403`).

### Xodimlar (`staff`)

| So'rov | Izoh |
|---|---|
| `POST /staff` `{fullName, phone, email, password, roleId?}` | `201` + profil; email va parol majburiy (kirish: parol → emailga kod) |
| `PATCH /staff/{id}` `{fullName?, email?, roleId?}` | `roleId: null` — rolsiz (mentorlik qoladi) |
| `POST /staff/{id}/password` `{password}` | `204`; barcha sessiyalari bekor |

Xatolar: `PHONE_TAKEN` (talaba bo'lsa ham), `EMAIL_TAKEN` (`422`); telefon formati, zaif parol — `400`.
"Super admin" rolini faqat super admin beradi (`403`).

### Rollar (`staff`)

| So'rov | Izoh |
|---|---|
| `GET /roles` | `{items: [{id, name, description, locked, staff, permissions: ["applications.view", …]}], resources: [{key, label}], actions: [{key, label}]}` — matritsa uchun |
| `POST /roles` `{name, description?, permissions[]}` | `201` |
| `PATCH /roles/{id}` | `permissions` berilsa to'liq almashtiriladi |
| `DELETE /roles/{id}` | rolda xodim bo'lsa `422 ROLE_IN_USE`, `details.staff` |

"Super admin" (`locked`) o'zgarmaydi/o'chmaydi (`NOT_ALLOWED`); nomi takror — `NAME_TAKEN`; noma'lum ruxsat — `400`.

### To'lovlar (`payments`)

To'lov — billing (birdarcha). Dizayndagi Click/Payme, karta, "qaytarish" — yo'q: pul qaytarilishi
billing/buxgalteriyada; bizda **`needsAttention`** — bekor qilingan/muddati o'tgan invoice to'langan yoki guruhda
joy qolmagan (talaba o'qishga yozilmagan). Admin hal qilib, izoh bilan belgilaydi.

| So'rov | Izoh |
|---|---|
| `GET /payments?month=YYYY-MM&status=pending\|paid\|expired\|cancelled&needsAttention=true&courseId=&groupId=&q=&sort=createdAt\|paidAt\|amount` | `counts {pending, paid, expired, cancelled, needsAttention}`, `pageTotal`; `month` — shu oyda yaratilgan yoki to'langan; `q` — invoice raqami, ism, telefon, JShShIR |
| `GET /payments/summary?month=` (standart — joriy oy) | `{month, paid {total, count}, pending {total, count}, closed {count}, needsAttention, byCourse: [{course, total, count}]}` |
| `GET /payments/export` (o'sha filtrlar) | Excel, oxirida "Jami to'langan" |
| `GET /payments/{id}` | invoice |
| `POST /payments/{id}/check` | billing'dan tekshirish (raqami yo'q bo'lsa — billing'da ochadi); billing javob bermasa `503` |
| `POST /payments/{id}/mark-paid` `{comment}` | qo'lda to'langan (kvitansiya tekshirilgach); allaqachon to'langan — `422 ALREADY_PAID` |
| `POST /payments/{id}/resolve` `{comment}` | "e'tibor kerak" hal qilindi; muammo yo'q bo'lsa `422 NOT_ALLOWED` |

Invoice: `{id, number, candidate {id, name, phone}, course, group, applicationId, amount, status, createdAt,
expiresAt, paidAt, paidSource (billing_webhook | billing_check | admin_check | admin:<telefon> | mock), needsAttention, cancelReason,
lastError, payUrl}`.

### Sozlamalar (`settings`)

`GET /settings` → `{learning: {…}, updatedAt, integrations: [{key, title, connected, mode: mock|real|off}],
integrationMode}`. Integratsiya kalitlari ko'rsatilmaydi va bu yerdan o'zgartirilmaydi (`.env`).

`PATCH /settings` — `learning` maydonlari (qisman):

| Maydon | Standart | Nima |
|---|---|---|
| `videoMinWatchPct` | 95 | YANGI video darsda ko'rish foizi |
| `quizPassScore` | 70 | YANGI kichik testda o'tish foizi |
| `examQuestionCount`, `examTimeLimitMin`, `examAttempts`, `examPassScore` | 25, 30, 3, 70 | YANGI bo'lim testi |
| `liveLinkBeforeMin` | 0 | Zoom havolasi talabaga boshlanishidan necha daqiqa oldin ochiladi (0 — doim ko'rinadi) |
| `liveReminderMin` | 60 | jonli dars eslatmasi (sayt + SMS) boshlanishidan necha daqiqa oldin; 0 — yuborilmaydi (10c) |
| `taskLateHours` | 48 | bosh sahifada topshiriq "kechikkan" hisoblanadigan soat |

Standart qiymatlar faqat **yangi** yaratiladigan video/test/bo'lim testiga ta'sir qiladi — mavjudlari o'zgarmaydi
(har birini o'zida tahrirlash mumkin). `liveLinkBeforeMin`, `liveReminderMin` va `taskLateHours` darhol amal qiladi.

---

## 9e-bosqich: talabalarni Excel'dan guruhga biriktirish ✅ (2026-12-16)

Admin guruh yaratadi, keyin guruh sahifasida Excel yuklaydi. Ruxsat: `candidates` — shablon `view`, yuklash
`create` (mentorlik bilan bo'lmaydi). Qoidalar (foydalanuvchi qarori):

- ma'lumot Excel'dagidek olinadi (IIV'ga murojaat yo'q);
- talaba **to'lovsiz, darhol o'qiydi**: ariza tasdiqlangan + to'langan deb yoziladi, invoice yo'q. Shu guruhga
  ochiq invoice'i bo'lsa — bekor qilinadi;
- telefon va JShShIR saytdagi bitta talabaniki bo'lsa — ma'lumoti o'zgarmaydi, faqat guruhga qo'shiladi
  (`existing`); shu guruhda allaqachon bo'lsa — o'tkazib yuboriladi (`already`);
- bo'sh o'rindan ko'p bo'lsa ham saqlanadi; joy to'lsa qabul odatdagidek yopiladi (to'lamagan arizalar rad);
- **xato qator bo'lsa hech narsa saqlanmaydi**;
- yangi talabaga login va parol SMS va emailda (server `.env`: `CANDIDATE_IMPORT_SMS`, `CANDIDATE_IMPORT_EMAIL`).
  Xabar yuborilmasa ham import saqlanadi (`notified.failed`).

| So'rov | Izoh |
|---|---|
| `GET /groups/{id}/candidates/template` | Excel shablon: "Talabalar" varag'i (faqat sarlavha — shu o'qiladi), "Namuna" varag'i |
| `POST /groups/{id}/candidates/import?dryRun=true` (multipart `file`) | tekshirish: `{new, existing, already, saved: false}` |
| `POST /groups/{id}/candidates/import` | `201 {new, existing, already, saved: true, notified: {sms, email, failed}}` |

Xato: `400 VALIDATION_ERROR`, `details: {rows: [{row, message}], new, existing, already}` (`row` — Excel qator
raqami; `null` — fayl bo'yicha, masalan "Faylda talaba yo'q."). Excel o'qilmasa — `details.fields.file`.
Bir faylda ko'pi bilan 1000 talaba.

Ustunlar (1-qator sarlavha; registration profiliga o'xshash):

| Ustun | Majburiy | Format |
|---|---|---|
| Telefon | ✅ | `998901234567` (9 raqam ham bo'ladi, bo'sh joy/belgilar olib tashlanadi) |
| JShShIR | ✅ | 14 raqam |
| Pasport | ✅ | `AB1234567` |
| Familiya, Ism | ✅ | |
| Otasining ismi, Tug'ilgan joyi, Pasport bergan idora | | matn |
| Tug'ilgan sana, Pasport amal qilish muddati | | `KK.OO.YYYY` (yoki Excel sanasi) |
| Jinsi | | `erkak` / `ayol` |
| Email | | yangi talabaga xat shu manzilga |

Qator xatolari: majburiy maydon bo'sh, format noto'g'ri, fayl ichida telefon/JShShIR takror, telefon xodimniki,
telefon yoki JShShIR saytda boshqa odam bilan bog'langan, talaba bu kursning boshqa guruhida o'qigan yoki u yerga
faol arizasi bor.

---

## 10a-bosqich: sertifikat ✅ (2026-12-16)

Foydalanuvchi qarorlari: sertifikatni **admin belgilaydi, tizim tavsiya qiladi**; PDF registration'dagidek, imzo
o'rnida QR. Yakuniy imtihon — 10b (pastda).

- **Tavsiya** (`recommended`): barcha darslar bajarilgan, barcha bo'lim testlari va (kursda bo'lsa) yakuniy imtihon
  o'tilgan; aks holda `reasons` (masalan `["3 ta dars bajarilmagan", "1 ta bo'lim testi o'tilmagan",
  "yakuniy imtihon topshirilmagan"]` yoki `"yakuniy imtihondan o'tolmadi"`). Tavsiya — maslahat: admin tavsiyasiz ham
  bera oladi.
- **Qaror** (`decision`): `issued` — sertifikat yaratiladi (raqam, PDF); `denied` — talabada "o'qidingiz, lekin
  o'tolmadingiz"; `null` — hali qaror yo'q. Berilgan sertifikatni o'chirib bo'lmaydi — bekor qilinadi.
- Guruhdagi hammaga qaror qilingach **guruh chati yopiladi** (`chatClosed: true`).
- **Raqamlash** (registration mantig'i): `MO 100001` — tarix bo'yicha davom etadi; qayd raqami — yil bo'yicha
  (sertifikat berilgan sana yili). Edu registration bilan to'qnashmasligi uchun alohida oraliqdan: oraliq boshi
  Sozlamalarda (`certificateNumberStart`, `certificateRegisterStart`, standart 100000). Raqam hech qachon
  takrorlanmaydi va qayta ishlatilmaydi (bekor qilinganniki ham).
- Sertifikatdagi ma'lumot berilgan paytdagidek saqlanadi (F.I.Sh. — IIV ma'lumotidan, kurs nomi, soat, guruh
  sanalari) — kurs keyin o'zgarsa ham sertifikat o'zgarmaydi.

### Admin (`candidates`: ko'rish — `view`, qaror — `update`, bekor qilish — `delete`)

| So'rov | Izoh |
|---|---|
| `GET /groups/{id}/certificates` | `{groupFinished, counts {total, recommended, issued, denied, undecided}, items}` |
| `POST /groups/{id}/certificates` | `{action: issue\|deny\|clear, enrollmentIds?: [], recommended?: true, issuedOn?: "YYYY-MM-DD", note?}` → `{done, skipped: [{enrollmentId, candidate, reason}], chatClosed, ...ro'yxat}` |
| `GET /certificates?q=&courseId=&groupId=&year=&valid=true\|false&sort=number\|issuedOn` | reestr (`q` — raqam, F.I.Sh., telefon, JShShIR) |
| `GET /certificates/{id}` · `GET /certificates/{id}/pdf` | |
| `POST /certificates/{id}/revoke` `{reason}` | bekor qilish; qaror bo'shaydi — qayta berilsa YANGI raqam |

`items[]`: `{enrollmentId, candidate, status, progress, lessonsDone, lessonsTotal, examsPassed, examsTotal,
finalExam (10b, yo'q bo'lsa null), recommended, reasons, decision, decidedAt, decisionNote, certificate}`.
`recommended: true` bilan `issue` — tavsiya qilingan va hali qaror qilinmaganlarning hammasiga. Guruhda bo'lmagan id → `422 NOT_IN_GROUP`.

Sertifikat: `{id, number: "MO 100001", registerNumber, registerYear, code, fullName, candidate, course, group,
courseTitle, hours, startsOn, endsOn, issuedOn, valid, revokedAt, revokedReason}`.

Sozlamalar (`GET/PATCH /settings`) — yangi guruh `certificate`: `certificateNumberStart`,
`certificateRegisterStart`, `certificateSignerTitle` (standart "Boshliq"), `certificateSignerName` (standart "Lutfiyev N.G'").

### Talaba (`/api/v1`)

| So'rov | Izoh |
|---|---|
| `GET /certificates` | `{items: [{id, number, registerNumber, fullName, courseId, courseTitle, group {id, title}, hours, startsOn, endsOn, issuedOn, valid, verifyCode}]}` |
| `GET /certificates/{id}/pdf` | faqat o'ziniki |
| `GET /enrollments`, `GET /courses/{id}/enrollment` | yangi maydon `certificate: {decision: issued\|denied\|null, id, number, issuedOn}` |

### Ochiq tekshirish (QR) — tokensiz

| So'rov | Izoh |
|---|---|
| `GET /certificates/verify/{code}` | `{valid, number, registerNumber, fullName, courseId, courseTitle, group, hours, startsOn, endsOn, issuedOn, revokedAt}`; topilmasa `404` |
| `GET /certificates/verify/{code}/pdf` | bekor qilingan bo'lsa `410 CERTIFICATE_REVOKED` |

`code` — 32 belgili tasodifiy kod. **QR ichida — to'g'ridan-to'g'ri PDF fayl yo'li** (registration'dagidek,
foydalanuvchi qarori 2026-12-16): `BACKEND_URL/api/v1/certificates/verify/{code}/pdf`. Tekshirish sahifasi hozircha
QILINMAYDI; keyin yagona tekshirish sahifasi bo'lganda `.env` dagi `CERTIFICATE_VERIFY_URL` bilan almashtiriladi.
`GET /certificates/verify/{code}` (JSON) o'sha sahifa uchun tayyor turadi.

## 10b-bosqich: yakuniy imtihon ✅ (2026-12-16)

Foydalanuvchi qarorlari (2026-12-16):
- Kursga moslanadi: **test qismi** (savollar banki) va/yoki **namunalarni baholash qismi** (talaba yozuv/rasm/faylni
  tinglab darajasini qo'yadi). Ikkalasi bo'lsa — har birining o'z o'tish bali, **ikkalasidan ham o'tish shart**.
- **Namuna balli** (sozlanadi): rasmiy baho bilan aniq mos — 1, bir pog'ona farq — `nearPoints` (standart 0.5), undan
  ko'p yoki baholanmagan — 0. Ball = yig'indi / namunalar soni × 100% (yarim yuqoriga yaxlitlanadi).
  Masalan, darajalar A2–B1–B2–C1, 3 namuna: B1→B1 (1) + C1→B2 (0.5) + C1→A2 (0) = 1.5 / 3 = 50%.
- **Ochiladi**: hamma darslar bajarilib, hamma bo'lim testlari o'tilgach (guruh boshlangan bo'lishi kerak).
- **Urinishlar**: `attempts` ta, qayta ko'rish sikli YO'Q (bo'lim testidan farqi — material nollanmaydi). Tugasa
  `failed` ("o'tolmadi"); admin qo'shimcha urinish bera oladi (`POST /candidates/{id}/extra-attempt` yakuniy imtihon
  id'si bilan). Guruh tugasa ham `failed` (qo'shimcha urinish berilsa — yana `available`).
- Yakuniy imtihon o'tilmaguncha o'qish `completed` bo'lmaydi; natija sertifikat **tavsiyasiga** kiradi (10a).
- Rasmiy baho (`expertLevel`) va to'g'ri javoblar talabaga **hech qachon** qaytarilmaydi — natijada faqat ballar.
- Kursda yakuniy imtihon bo'lmasa (yoki ikkala qismi ham bo'sh: faol savol/namuna yo'q) — hech narsani to'smaydi.

### Talaba (`/api/v1`)

| So'rov | Izoh |
|---|---|
| `GET /courses/{id}/enrollment` (va `/enrollments`) | yangi maydon `finalExam: {examId, status, attemptsUsed, attemptsAllowed, attemptsLeft, inProgress}` yoki `null` |
| `GET /courses/{id}/final-exam` | qoidalar va holat (pastda); kursda yo'q — `404 NOT_FOUND` |
| `POST /courses/{id}/final-exam/attempts` | boshlash (ochiq urinish bo'lsa — o'sha) → urinish; xato: `422 FINAL_LOCKED` / `ATTEMPTS_EXHAUSTED` / `COURSE_ENDED` / `EXAM_PASSED` |
| `GET /courses/{id}/final-exam/attempt` | joriy urinish yoki `null` |
| `PUT /attempts/{id}/answers/{questionId}` `{optionId}` | test savoliga javob (bo'lim testidagi bilan bir xil) |
| `PUT /attempts/{id}/ratings/{sampleId}` `{level}` | namunaga daraja (`levels` dan biri; aks holda `400`); `noReturn` bo'lsa qayta o'zgartirish — `409 ANSWER_LOCKED` |
| `POST /attempts/{id}/submit` | topshirish → natija |
| `GET /courses/{id}/final-exam/result` | oxirgi natija yoki `null` |

`GET /final-exam`:
```json
{"id": "…", "kind": "final", "title": "Yakuniy imtihon", "examId": "…", "status": "locked|available|passed|failed",
 "attemptsUsed": 0, "attemptsAllowed": 2, "attemptsLeft": 2, "inProgress": false,
 "access": {"allowed": false, "reason": "final_locked", "message": "Avval hamma darslar va bo'lim testlarini tugating."},
 "timeLimit": 3600, "noReturn": true,
 "test": {"questionCount": 10, "passScore": 70},
 "samples": {"count": 5, "passScore": 60, "levels": ["A2", "B1", "B2", "C1"], "exactPoints": 1, "nearPoints": 0.5},
 "lastResult": null}
```
`test` / `samples` — qism bo'lmasa `null`. Urinish (bo'lim testidagi shakl + yakuniy maydonlar; vaqt epoch ms):
`{id, quizId, courseId, deadline, submittedAt, noReturn, cycle: 1, answers: {questionId: optionId}, questions: [...],
kind: "final", examId, levels, ratings: {sampleId: level}, samples: [{id, title, instruction, media: [{kind:
audio|video|image|file, url}]}]}`. Vaqt tugasa urinish o'zi yopiladi (baholanmagan namuna — 0).

Natija: `{examId, kind: "final", passed, test: {correct, total, score, passScore, passed} | null,
samples: {points: 1.5, total: 3, score: 50, passScore, passed} | null, attemptsLeft, failed, submittedAt,
autoSubmitted}`.

### Admin (`content` — sozlash; natijalar/qo'shimcha urinish — `candidates`)

| So'rov | Izoh |
|---|---|
| `GET /courses/{id}/final-exam` | sozlamalar yoki `null` |
| `PUT /courses/{id}/final-exam` | yaratish (`201`) yoki sozlash: `{title, hasTest, hasSamples, questionCount, passScore, sampleCount (0 — hammasi), samplePassScore, nearPoints (0–1), levels: ["A2","B1","B2","C1"], timeLimitMin (yangi — 60), attempts, shuffleQuestions (savollar va namunalar), shuffleOptions, noReturn}`; ikkala qism ham `false` — `400`; namunada bor yoki talaba tanlagan darajani olib tashlash — `400`/`409` |
| `DELETE /courses/{id}/final-exam` | urinish bo'lsa `409 CONTENT_IN_USE` |
| `GET/POST /exams/{examId}/questions`, `…/questions/template`, `…/questions/import`, `PATCH/DELETE /exam-questions/{id}` | test qismining banki — bo'lim testidagi endpointlar (yakuniy imtihon id'si bilan) |
| `GET /exams/{examId}/samples` | namunalar: `{items: [{id, order, title, instruction, expertLevel, active, ratings, exactPct, nearPct, media: [{id, kind, url, fileName}]}]}` |
| `POST /exams/{examId}/samples` | `{title, instruction?, expertLevel, active?, media: [{mediaId}]}` (fayl — `POST /uploads`, kamida bitta) |
| `PATCH /exam-samples/{id}` | `media` — to'liq ro'yxat (`{id}` — qoladi, `{mediaId}` — yangi); `active: false` — nofaol |
| `DELETE /exam-samples/{id}` | baholangan yoki ochiq urinishda bo'lsa `409 CONTENT_IN_USE` (nofaol qiling) |
| `GET /exams/{examId}` | sozlamalar + `stats` (bo'lim testidagidek + `averageSampleScore`, `samples` — namuna bo'yicha aniq/bir pog'ona foizi) |

Imtihon tanasi: bo'lim testidagi maydonlar + `final: true`, `module: null`, `hasTest`, `hasSamples`, `sampleCount`,
`samplePassScore`, `nearPoints`, `levels`, `samples`, `samplesActive`. `/exams` ro'yxatida faqat bo'lim testlari.
Talabalar: `summary` da (`/candidates`, `/candidates/{id}`, guruh ro'yxati) `finalExam: {examId, moduleId: null,
status, attemptsUsed, attemptsAllowed, attemptsLeft, extra, cycle, bestScore, inProgress}` yoki `null`;
`/candidates/{id}/exams` va bosh sahifa `exams` da `final: true`, `sampleScore`. Kurs nashr tekshiruvi (`issues`):
`final_small_bank`, `final_no_samples` (ogohlantirish).

## 10c-bosqich: bildirishnomalar va profil statistikasi ✅ (2026-12-16)

Foydalanuvchi qarorlari (2026-12-16): sayt ichida doim, ba'zilari SMS/email bilan; **sozlama sahifasi yo'q —
hammasi majburiy** (kanalni butunlay o'chirish faqat serverda: `.env` `NOTIFY_SMS`, `NOTIFY_EMAIL`).

| Hodisa (`kind`) | Qachon | Sayt | SMS | Email |
|---|---|---|---|---|
| `live_reminder` | jonli dars boshlanishidan `liveReminderMin` (60) daqiqa oldin; Zoom havolasi bilan (saytda havola hali yopiq bo'lsa — havolasiz) | ✅ | ✅ | — |
| `task_reviewed` | mentor topshiriqni qabul qildi / qaytardi (izohi bilan) | ✅ | — | ✅ |
| `certificate_issued` | admin sertifikat berdi (raqami bilan) | ✅ | ✅ | ✅ |

Jonli dars eslatmasi — cron `send_live_reminders` (har 5 daqiqada); har seansga bir marta, vaqt ko'chirilsa
yangi vaqtga qayta. Faqat faol o'qishdagilarga.

### Talaba (`/api/v1`)

| So'rov | Izoh |
|---|---|
| `GET /me/notifications?unread=true&page=1&limit=20` | `{unread, items: [{id, kind, title, body, data, read, readAt, createdAt}], page, limit, total}` — yangilari birinchi |
| `PATCH /me/notifications` | `{ids: [...]}` yoki `{all: true}` → `{unread}`; ikkalasi ham bo'lmasa `400` |
| `GET /me/stats` | `{coursesCompleted, hoursLearned, streakDays, activeToday}` (`newD` `ProfileStats`) |

`data` — havola uchun: `live_reminder` → `{courseId, lessonId, startsAt}`, `task_reviewed` → `{courseId, lessonId,
status}`, `certificate_issued` → `{certificateId, courseId}`. Qo'ng'iroqcha belgisi uchun `unread` dan foydalaning.

Statistika: `coursesCompleted` — o'qishi tugagan kurslar (darslar + testlar + yakuniy imtihon); `hoursLearned` —
bajarilgan darslar davomiyligi yig'indisi (soat, 0.1 aniqlikda); `streakDays` — ketma-ket faol kunlar (bugun hali
kirmagan bo'lsa ham kechagacha uzilmaydi).

---

## 10d-bosqich: admin hisobotlari ✅ (2026-12-17)

Kurslar va guruhlar kesimida: qabul → o'qish → natija → sertifikat → tushum. Hisob **guruh kogortasi** bo'yicha:
`from`/`to` — guruh **boshlangan** sana oralig'i; shu guruhlarning arizalari, talabalari, imtihonlari, qatnashuvi,
sertifikatlari va to'lovlari olinadi. Shuning uchun sonlar bir-biriga mos keladi. Guruhsiz (tekin) o'qishlar
kirmaydi. Shaxsiy ma'lumot yo'q, faqat sonlar.

Ruxsat: `candidates.view` **yoki** `payments.view` (standart "Moliyachi" roli ham ko'radi). To'lov ruxsati bo'lsa —
hamma guruh; faqat mentorlik bo'lsa — o'z guruhlari; boshqalarga `403`. `applications`/`approved` —
`applications.view`, `revenue` — `payments.view` bo'lmasa `null`.

| So'rov | Izoh |
|---|---|
| `GET /reports?from=2026-01-01&to=2026-12-31&courseId=` | hammasi ixtiyoriy; sana xato yoki `from > to` → `400 VALIDATION_ERROR` |
| `GET /reports/export` | xuddi shu filtrlar; Excel: "Kurslar" (oxirida "Jami") va "Guruhlar" varaqlari; amallar jurnaliga `report.export` |

```json
{
  "period": {"from": "2026-01-01", "to": null},
  "totals": {"groups": 3, "...": "pastdagi ko'rsatkichlar"},
  "courses": [{"course": {"id", "title"}, "groups": 2, "...": "ko'rsatkichlar"}],
  "groups": [{"group": {"id", "title"}, "course": {"id", "title"}, "startsOn", "endsOn",
              "state": "upcoming | running | finished", "...": "ko'rsatkichlar"}]
}
```

| Ko'rsatkich | Ma'nosi |
|---|---|
| `applications`, `approved` | shu guruhlarga arizalar; ulardan tasdiqlangani (keyin avtomatik yopilganlar ham) |
| `enrolled`, `active`, `completed`, `failed` | o'qishga yozilganlar; o'qimoqda / tugatdi / o'tolmadi |
| `passRate` | `completed / (completed + failed)` %, hali hech kim tugatmagan bo'lsa `null` |
| `certificates` | amaldagi (bekor qilinmagan) sertifikatlar |
| `attendanceRate` | jonli darslarda belgilanganlar ichida qatnashgani %, belgi yo'q bo'lsa `null` |
| `moduleExamPassRate` | bo'lim testlari: topshirilgan urinishlar ichida o'tgani % |
| `finalTaken`, `finalPassed` | yakuniy imtihonni topshirgan talabalar; ulardan o'tgani |
| `revenue` | to'langan invoice'lar yig'indisi (so'm) |

---

## Keyingi bosqichlar (reja)

Yo'llar frontenddagi `entities/*/api/requests.ts` izohlaridan olingan. Bosqich
boshlanganda shakllari aniqlashtirilib, shu yerga yoziladi.

| Bosqich | Endpointlar |
|---|---|
| 11. Infra | PostgreSQL, Celery (SMS/email fonda), deploy, nginx, cron'lar |

Frontendda hozir yo'q, qo'shilishi kerak bo'lgan sahifalar: guruh tanlash,
invoice/to'lov, yakuniy imtihon (API — 10b), sertifikatlar, "Kurslarim"da "o'tolmadingiz"
holati, ro'yxatdan o'tishda SMS kod qadami, parolni tiklash.
