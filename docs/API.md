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

Har qanday xato (4xx) bir xil ko'rinishda:

```json
{
  "detail": "Kod noto'g'ri.",
  "code": "invalid_code",
  "fields": { "smsCode": ["Kod noto'g'ri."] }
}
```

- `detail` — foydalanuvchiga ko'rsatsa bo'ladigan matn (o'zbekcha).
- `code` — frontend shart tekshirishi uchun.
- `fields` — faqat forma xatolarida; kalitlar so'rovdagi maydon nomlari.
- Ba'zi xatolarda qo'shimcha maydon bor, masalan `retryAfter` (soniya).

Umumiy kodlar: `validation_error` (400), `not_authenticated` (401),
`token_not_valid` (401), `permission_denied` (403), `not_found` (404),
`throttled` / `too_many_attempts` (429, `retryAfter` bilan),
`service_unavailable` (503 — tashqi tizim javob bermadi).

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

## 2-bosqich: kurs kontenti ✅ (2026-12-12)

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
      { "id": "6b98…", "number": "1.1", "kind": "video", "title": "Kirish", "duration": 600 }
    ]
  }]
}
```

- `404 not_found` — kurs yo'q, saytda ko'rinmaydi yoki id noto'g'ri.
- `curriculum[].examId` — bo'lim testi; test kiritilmagan bo'limda `null`.
- `lessons[].kind`: `video` | `reading` | `rating` | `discussion` | `homework` | `live`.
- `duration` (dars) — soniya; `duration` (bo'lim) — tayyor matn.
- **Muhim farq:** kurs sahifasida dars **mazmuni yo'q** — faqat reja (raqam,
  turi, nomi, davomiyligi). `videoUrl`, `transcript`, `samples`, `levels`,
  `prompt`, `startsAt`/`joinUrl` kursga yozilgan nomzodga alohida so'rov bilan
  beriladi (5-bosqich: `GET /courses/{courseId}/lessons/{lessonId}`). Sabab:
  pullik kurs videolari va baholash namunalari ochiq bo'lmasligi kerak.
  Frontenddagi `LessonPage` darsni `course.curriculum` dan emas, shu so'rovdan
  olishi kerak bo'ladi.
- Jonli dars vaqti va havolasi kursda emas, **guruhda** belgilanadi (har
  guruhning Zoom vaqti boshqa) — 3/6-bosqich.

---

## Keyingi bosqichlar (reja)

Yo'llar frontenddagi `entities/*/api/requests.ts` izohlaridan olingan. Bosqich
boshlanganda shakllari aniqlashtirilib, shu yerga yoziladi.

| Bosqich | Endpointlar |
|---|---|
| 3. Guruh + ariza | `GET /applicant/profile`, `POST /applicant/documents/{id}/fetch`, `POST /applications`, `GET /applications`, `POST /courses/{courseId}/enroll` (tekin kurs) |
| 4. To'lov | `GET /payments`, `GET /payments/{id}` (invoice) |
| 5. O'qish | `GET /courses/{courseId}/lessons/{lessonId}` (dars mazmuni), `GET /enrollments`, `GET /courses/{courseId}/enrollment`, `PATCH /courses/{courseId}/lessons/{lessonId}/progress`, `POST …/lessons/{lessonId}/complete`, `GET/POST …/lessons/{lessonId}/submission`, `GET/POST …/lessons/{lessonId}/posts`, `GET /courses/{courseId}/quizzes/{quizId}`, `GET …/access`, `POST …/attempts`, `GET …/attempt`, `PUT /attempts/{attemptId}/answers/{questionId}`, `POST /attempts/{attemptId}/submit`, `GET …/result` |
| 7. Yakuniy imtihon, sertifikat | `GET /final-exam/{courseId}`, `POST …/submit`, `GET /certificates`, `GET /verify/{number}` (ochiq) |
| 8. Qolganlar | `GET /me/stats`, `GET/PATCH /me/notifications` |

Frontendda hozir yo'q, qo'shilishi kerak bo'lgan sahifalar: guruh tanlash,
invoice/to'lov, yakuniy imtihon, sertifikatlar, "Kurslarim"da "o'tolmadingiz"
holati, ro'yxatdan o'tishda SMS kod qadami, parolni tiklash.
