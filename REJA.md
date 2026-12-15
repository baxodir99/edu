# edu — backend rejasi

Tuzilgan: 2026-12-11. Holat: reja, kod hali yozilmagan.

Frontend: `edu/front`, `newD` branch (FSD, React 19). Backend: Django 5.2 + DRF +
PostgreSQL. Eski `v1edu` bilan aralashtirilmaydi — yangi loyiha.

## Loyiha nima

BMBA'ning Multilevel imtihon baholovchilari (Speaking / Writing examiner) uchun
malaka oshirish platformasi. Hozir bu ish bilimera.uz (LearnWorlds) da qo'lda
qilinmoqda: o'quvchilar qo'lda qo'shiladi, yakuniy topshiriq Google Form'da
yig'iladi, baholar qo'lda solishtiriladi. Bizning tizim shularni avtomatlashtiradi.

## Talaba yo'li

```
Ro'yxatdan o'tish (JShShIR + pasport → IIV, telefon SMS kodi, email, parol)
 → Guruhni tanlash (masalan: Speaking, sentabr, 48 soat, 200 o'rin)
 → Ariza (chet tili sertifikati — ixtiyoriy yuklaydi; diplom/mehnat hozircha yo'q)
 → Admin tasdiqlaydi yoki rad etadi
 → To'lov (invoice; tekin guruhda bu qadam yo'q)
 → O'qish: bo'limlar → bo'lim testi → keyingi bo'lim
 → Yakuniy imtihon (namunalarni baholash, rasmiy baholar bilan solishtirish)
 → Admin guruh ro'yxatida ptichka qo'yadi → sertifikat → talaba sahifasida
```

## Asosiy tushunchalar (modellar)

| Tushuncha | Mazmuni |
|---|---|
| Foydalanuvchi | talaba (IIV ma'lumotlari bilan); xodim: admin, mentor |
| Kurs (dastur) | bir marta tuziladi: bo'limlar → darslar (video, o'qish, baholash mashqi, muhokama, uy vazifasi, jonli dars), bo'lim testlari, yakuniy imtihon |
| Guruh | kursning bitta oqimi: sanalar (1–2 oy), o'rinlar soni, narx (0 = tekin), ariza qabul muddati, bo'limlar ochilish sanalari, jonli dars vaqtlari |
| Ariza | guruhga; hujjatlar; holat: qoralama → ko'rib chiqilmoqda → tasdiqlandi / rad etildi (sabab bilan) |
| To'lov | invoice (registration'dagi billing'dan olinadi); kutilmoqda → to'landi / muddati o'tdi |
| O'qish | talabaning guruhdagi holati: darslar progressi, test urinishlari, holat (o'qimoqda / tugatdi / to'xtatildi / o'tolmadi) |
| Yakuniy imtihon | namunalar to'plami + rasmiy baholar; talaba bahosi bilan solishtirib ball |
| Sertifikat | admin ptichkasi bo'yicha generatsiya (PDF + QR), talaba kabinetida |

## Qoidalar (foydalanuvchi qarorlari, 2026-12-11)

Kurs turlari:

| | Pullik (guruh) | Tekin (ochiq) |
|---|---|---|
| Kim ochadi | admin, guruh sifatida | admin |
| Ariza va tasdiq | kerak | yo'q — talaba o'zi yoziladi |
| To'lov | invoice | yo'q |
| Jonli (Zoom) dars | har bo'limda bor | yo'q |
| O'rinlar soni | bor (masalan 200) | cheklanmagan |

Ariza va to'lov:
- Arizani admin tasdiqlaydi yoki rad etadi; tasdiqdan keyin to'lov ochiladi.
- Rad etilgan arizani qayta topshirish mumkin — qabul yopilmaguncha va joy
  to'lmaguncha (cheklov soni yo'q).
- Invoice 30 kun amal qiladi. Joy to'lib qolsa yoki qabul yopilsa, to'lanmagan
  invoice'lar va ko'rib chiqilmagan arizalar avtomatik rad etiladi.

O'qish:
- Darslar ketma-ket: darsni tugatsa keyingisi ochiladi (sanaga bog'liq emas).
- Video kamida 95% ko'rilishi kerak.
- Har bo'limda (pullik guruhda) bitta Zoom dars bo'ladi; vaqtini admin
  belgilaydi — bitta vaqt, talaba tanlamaydi.
- Bo'lim testi: o'tmasa — o'sha bo'limni qayta o'qiydi.
- Urinishlar soni (bo'lim testi va yakuniy imtihon uchun alohida) va o'tish
  chegaralari — **admin panelda sozlanadi**.
- Limitdan keyin o'tolmasa — kursdan qoladi, sertifikat yo'q; "Kurslarim"da
  "o'qidingiz, lekin o'tolmadingiz".
- Uy vazifasiga mentor baho qo'yishi ixtiyoriy.

Yakuniy imtihon va sertifikat:
- Yakuniy imtihon: namunalarni baholash, rasmiy baholar bilan solishtirish;
  formula parametrlari va o'tish chegarasi admin panelda sozlanadi.
- Sertifikatni admin guruh ro'yxatidan ptichka bilan beradi → generatsiya.
- Generatsiya registration'dagi mexanizm asosida (Excel yuklab sertifikat
  generatsiya): `registration/backend/apps/certificates/` — `admin.py`
  (`process_excel`, `certificate_generate`), `services/pdf.py`, `services/qr.py`,
  `services/results.py`, `tasks.py`. Ish boshlanganda o'rganiladi.

Rollar:
- Xodimlar: **admin** va **mentor**.
- Talabalar — oddiy foydalanuvchilar, alohida rol shart emas.

## Bosqichlar

Boshlanishi: 2026-12-14 (dushanba). 1 ish kuni = 1 dasturchi kuni.
Har bosqich oxirida frontendchi o'sha qismni ulaydi.

| # | Bosqich | Nima qilinadi | Kun | Sana | Natija (frontendda nima ishlaydi) |
|---|---|---|---|---|---|
| 0 | Kelishuv | ochiq savollarni hal qilish; frontendchi bilan API yo'llari va javob shakllari | 1 | 14-dek | yozilgan API shartnomasi |
| 1 | Asos + akkaunt | loyiha, sozlamalar, PostgreSQL, JWT, xato formati, Swagger; IIV, captcha, SMS/email kodi, ro'yxatdan o'tish, kirish, parolni tiklash, profil | 3 | 15–17-dek | login va ro'yxatdan o'tish |
| 2 | Kurs kontenti | kurs, bo'lim, 6 turdagi dars, mentor, sharhlar; admin panelda kontent kiritish; video saqlash | 3 | 18–22-dek | katalog, kurs sahifasi |
| 3 | Guruh + ariza | guruh (sana, o'rin, narx, qabul muddati); ariza, hujjatlarni integratsiyadan tortish, sertifikat yuklash; admin tasdiqlash / rad etish, qayta topshirish; tekin kursga to'g'ridan-to'g'ri yozilish | 3 | 23–25-dek | ariza topshirish, "Arizalarim", tekin kursga yozilish |
| 4 | To'lov | registration'dagi invoice (30 kun); holatni tekshirish (cron); to'langach o'qishga yozish; joy to'lsa yoki qabul yopilsa — to'lanmagan invoice va arizalarni avtomatik rad etish | 2 | 28–29-dek | "To'lovlar" sahifasi |
| 5 | O'qish mexanizmi | darslar ketma-ket ochilishi, video 95%, o'qish / baholash mashqi / muhokama / uy vazifasi topshirish, bo'lim testi (vaqt, sozlanadigan urinishlar, server baholaydi), bo'limni qayta o'qish, kursdan chiqish ("o'tolmadingiz") | 5 | 30-dek – 7-yan | butun o'quv jarayoni |
| 6 | Mentor ishi | ekspert baholari, muhokamaga javob, uy vazifasini ko'rish va (ixtiyoriy) baholash, har bo'limga bitta Zoom dars (vaqtini admin qo'yadi) | 3 | 8–12-yan | mentor admin panelda ishlaydi |
| 7 | Yakuniy imtihon + sertifikat | namunalar to'plami, rasmiy baholar, solishtirish va ball; guruh ro'yxatida ptichka, PDF + QR generatsiya, ochiq tekshirish sahifasi | 3 | 13–15-yan | yakuniy imtihon, sertifikat |
| 8 | Qolganlari | SMS/email xabarnomalar, bildirishnoma sozlamalari, profil statistikasi, admin hisobotlari | 1 | 16-yan | sozlamalar, profil |
| 9 | Ulash va topshirish | frontend bilan to'liq sinov, demo ma'lumot, serverga qo'yish | 3 | 19–21-yan | test serverda ishlaydi |

**Jami: ~27 ish kuni, taxminan 21-yanvar 2027.** 1-yanvar dam olish hisobga olingan.

## Frontendchiga kerak bo'ladigan yangi sahifalar

Frontendda hozir yo'q, backend bilan birga qo'shilishi kerak:

- guruh tanlash (ariza oldidan);
- to'lov: invoice ma'lumoti / to'lash tugmasi;
- yakuniy imtihon;
- sertifikatlar;
- "Kurslarim"da "o'tolmadingiz" holati;
- jonli darsda vaqt tanlash (agar shunday qaror qilinsa).

~~Admin va mentor uchun alohida frontend yo'q — birinchi versiyada Django admin
(unfold) ishlatiladi.~~ **2026-12-15 o'zgardi:** admin panel — alohida frontend (frontchi yozmoqda),
backend — `/api/admin/v1` (9-bosqich, docs/API.md); Django admin texnik zaxira bo'lib qoladi.
Rollar dinamik (ruxsatlar matritsasi), xodim faqat o'zi biriktirilgan guruhlarni ko'radi,
kirish — email kod (yoki parol), sessiya 6 soat.

## 0-bosqich savollari — hal qilindi (2026-12-11)

Javoblar yuqoridagi "Qoidalar" bo'limiga kiritildi. Qolgan ish: frontendchi
bilan API shartnomasini (yo'llar va javob shakllari) kelishish.

Qo'shimcha javoblar:
- Joy to'ldi = **to'langanlar** soni o'rinlar soniga yetdi.
- Tekin kursda **faqat bo'lim testlari** bor: yakuniy imtihon va sertifikat yo'q.
