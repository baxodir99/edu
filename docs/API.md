# API shartnomasi (frontend ↔ backend)

Frontend: `edu/front`, branch `newD`. Har bir bosqich tugaganda shu fayl
yangilanadi; to'liq va jonli tavsif — Swagger: `/api/docs/`.

## Umumiy qoidalar

| Qoida | Qanday |
|---|---|
| Manzil | `{API_BASE_URL}` = `https://<server>/api/v1` |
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
  `open` — tekin, nomzod o'zi yoziladi. Frontenddagi `Course` turida bu maydon
  yo'q — qo'shilishi kerak.
- `price` — kurs narxi, so'mda (0 — bepul). Narx kursda (dastur yaratilganda
  belgilanadi), guruhda emas; guruh invoice'i shu narxda ochiladi.
- `certificate` — `access` dan kelib chiqadi: tekin kursda sertifikat yo'q.
- `cover`, `mentor.photo` — yuklanmagan bo'lsa `null` (frontend o'z rasmini ko'rsatadi).
- `students` — hozircha `0`; 5-bosqichda haqiqiy son.
- `rating` / `reviewCount` — frontenddagi `averageRating()` o'rniga tayyor qiymat.
  `lessonCount` — `lessonCount()` o'rniga.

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
  kursga yozilgan nomzodga, dars ochiq bo'lsagina:
  `GET /courses/{courseId}/lessons/{lessonId}/material` (7-bosqich).
- Jonli dars vaqti va havolasi kursda emas, **guruhda** belgilanadi (har
  guruhning Zoom vaqti boshqa) — 3/6-bosqich.

---

## 3-bosqich: guruh va ariza ✅ (2026-12-12)

Nomzod yo'li: kurs sahifasi → guruhni tanlash → ariza formasi (IIV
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
invoice ochadi. Nomzod "To'lovlar" sahifasida ko'radi va `payUrl` orqali
to'laydi (yoki invoice raqami bilan istalgan to'lov ilovasida). To'langani
billing callback'i yoki har 10 daqiqadagi tekshiruv bilan aniqlanadi →
nomzod guruhga yoziladi.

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
- `number` `null` bo'lsa — billing'da hali ochilmagan (`note`: "Invoice tayyorlanmoqda").
- `date` — to'langan kun, aks holda yaratilgan kun. `method` — to'langanda matn.
- `note` — tayyor izoh.

Qoidalar:
- invoice **30 kun** amal qiladi; o'tsa ariza rad etiladi (`note` da sabab),
  qabul ochiq va joy bo'lsa nomzod "Qayta to'lov olish" bilan yangi invoice oladi (6-bosqich);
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
muddatini uzaytirsa, nomzodga SMS boradi ("joy ochildi"), `GET /applications` da
`canReinvoice: true` va `note` da tushuntirish chiqadi. Tugma bosilganda:

- ariza yana `approved`, yangi invoice ochiladi (`GET /payments` da `due`);
- eski bekor qilingan invoice tarixda qoladi (`cancelled`);
- admin qayta tasdiqlamaydi; joy **kim birinchi to'lasa** shuniki — joy yana to'lsa,
  to'lamaganlar yana avtomatik yopiladi.

Javob: `201` + ariza (`GET /applications` dagi shakl).

| Xato | Qachon |
|---|---|
| `404 NOT_FOUND` | ariza yo'q yoki boshqa nomzodniki |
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
- Nomzod uchun havola 7-bosqichdagi `GET …/lessons/{lessonId}/material` da keladi;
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

## Keyingi bosqichlar (reja)

Yo'llar frontenddagi `entities/*/api/requests.ts` izohlaridan olingan. Bosqich
boshlanganda shakllari aniqlashtirilib, shu yerga yoziladi.

| Bosqich | Endpointlar |
|---|---|
| 8. Zoom | qatnashuv (mentor belgilaydi; Zoom API keyin) |
| 9. Admin API | `/api/admin/v1` — admin frontendi uchun (mentor: jonli dars, topshiriq tekshiruvi, guruh progressi) |
| 10. Yakuniy imtihon, sertifikat | `GET /final-exam/{courseId}`, `POST …/submit`, `GET /certificates`, `GET /verify/{number}` (ochiq) |
| Keyin |  `GET /me/stats`, `GET/PATCH /me/notifications` |

Frontendda hozir yo'q, qo'shilishi kerak bo'lgan sahifalar: guruh tanlash,
invoice/to'lov, yakuniy imtihon, sertifikatlar, "Kurslarim"da "o'tolmadingiz"
holati, ro'yxatdan o'tishda SMS kod qadami, parolni tiklash.
