"""Namuna kontent matnlari (`seed_demo` uchun). Shaxslar to'qima; mavzular — BMBA dasturlari ruhida."""

PEXELS = "https://videos.pexels.com/video-files"
VIDEOS = [
    f"{PEXELS}/5028622/5028622-hd_1280_720_25fps.mp4",
    f"{PEXELS}/6804109/6804109-hd_1366_720_25fps.mp4",
]

MENTORS = [
    {
        "name": "Dilnoza Karimova",
        "position": "Ilmiy-o'quv amaliy markazi bo'lim boshlig'i",
        "bio": "Chet tilini baholash bo'yicha 12 yillik tajriba. Multilevel speaking baholovchilarini tayyorlash dasturi muallifi.",
        "phone": "998900000011",
        "colors": ("#7c3aed", "#c4b5fd"),
    },
    {
        "name": "Javohir Tursunov",
        "position": "Bosh mutaxassis, yozma ishlarni baholash",
        "bio": "Writing baholash rubrikalari va baholovchilarni kalibrlash bo'yicha mutaxassis. 300 dan ortiq baholovchini o'qitgan.",
        "phone": "998900000012",
        "colors": ("#0f766e", "#99f6e4"),
    },
    {
        "name": "Malika Rasulova",
        "position": "Metodist, test topshiriqlari bo'limi",
        "bio": "Test topshiriqlarini tuzish va ekspertiza qilish bo'yicha amaliy kurslar olib boradi.",
        "phone": "998900000013",
        "colors": ("#b45309", "#fde68a"),
    },
]

SPEAKING_MODULES = [
    ("Baholash fanining asosiy tushunchalari", [
        "Baholash va test: asosiy tushunchalar",
        "Formativ va summativ baholash",
    ]),
    ("Gapirish ko'nikmasini baholash nazariyasi", [
        "Produktiv ko'nikmalar va baholash maqsadi",
        "Baholash tamoyillari va mezonlari",
        "Monolog va dialog formatlari",
    ]),
    ("Band descriptorlar va rubrikalar", [
        "CEFR darajalari va band descriptorlar",
        "Analitik va golistik shkalalar",
    ]),
    ("Baholovchilar o'rtasida ishonchlilik", [
        "Inter-rater va intra-rater ishonchlilik",
        "Kalibrlash sessiyasi qanday o'tadi",
    ]),
    ("Audio yozuvlar asosida amaliy baholash", [
        "Yozuvni tinglash va qayd yuritish",
        "Chegaraviy javoblar bilan ishlash",
    ]),
    ("Baholash natijalari va izoh qoldirish", [
        "Tipik xatoliklar: halo effekti, markazga intilish",
        "Asoslangan va konstruktiv izoh yozish",
    ]),
]

WRITING_MODULES = [
    ("Yozma ishni baholash asoslari", [
        "Yozish ko'nikmasi nimani o'lchaydi",
        "Topshiriq turlari: xat, esse, grafik tavsifi",
    ]),
    ("Writing mezonlari", [
        "Task achievement va mazmun",
        "Coherence, cohesion va tuzilma",
        "Leksik va grammatik boylik",
    ]),
    ("Multilevel imtihonida yozishni baholash", [
        "Milliy tizim talablari",
        "Band descriptorlarni o'qish va qo'llash",
    ]),
    ("Amaliy baholash va moderatsiya", [
        "Namunaviy ishlarni birgalikda tahlil qilish",
        "Ballarni asoslash va moderatsiya",
    ]),
    ("Feedback va natijalar tahlili", [
        "Nomzodga foydali izoh yozish",
        "Baholovchi statistikasi va o'z-o'zini tekshirish",
    ]),
]

FREE_MODULES = [
    ("Test topshirig'i nima", [
        "Test topshirig'ining tuzilishi: shart, kalit, distraktor",
        "Yaxshi topshiriqning belgilari",
    ]),
    ("Distraktorlar bilan ishlash", [
        "Ishonarli distraktor qanday tuziladi",
        "Tipik xatolar va ularni tuzatish",
    ]),
    ("Topshiriqni ekspertizadan o'tkazish", [
        "Ekspertiza varaqasi",
        "Sinov natijalarini tahlil qilish",
    ]),
]

PARAGRAPHS = [
    "{title} — ushbu darsda mavzuning asosiy tushunchalari va ular baholash amaliyotida qanday qo'llanilishi ko'rib chiqiladi. Har bir qoida real imtihon javoblari misolida tahlil qilinadi.",
    "Baholovchi har doim belgilangan mezonlarga tayanadi: umumiy taassurot emas, balki band descriptordagi aniq tavsif bilan solishtirish natijasi baho bo'ladi. Shu sababli darsdagi misollarni rubrika bilan birga ko'rib chiqing.",
    "Dars oxirida o'zingizni tekshirish uchun qisqa savollar berilgan. Ularga javob berishda o'z baholash tajribangizdan misol keltirishga harakat qiling.",
]
CALLOUTS = [
    ("Muhim qoida", "Baho nomzodning umumiy taassurotiga emas, har bir mezon bo'yicha band descriptorga solishtirishga asoslanadi."),
    ("Eslatma", "Chegaraviy holatda ikki qo'shni darajaning tavsifini qayta o'qing va qaysi biri ko'proq mos kelishini asoslang."),
    ("Amaliy maslahat", "Yozuvni birinchi marta to'liq tinglang, ikkinchi marta esa har bir mezon bo'yicha qayd yuriting."),
]

SAMPLE_PROMPTS = [
    "Masofaviy ta'lim an'anaviy ta'limni to'liq almashtira oladimi? Fikringizni asoslang.",
    "Shaharlarda shaxsiy avtomobillardan foydalanishni cheklash kerakmi?",
    "Bo'sh vaqtingizni qanday o'tkazishni yoqtirasiz va nima uchun?",
    "Yoshlar uchun chet tilini bilish qanchalik muhim?",
    "Siz yashaydigan shaharda qanday o'zgarishlar bo'lishini xohlardingiz?",
]
EXPERT_LEVELS = ["B1", "B2", "A2", "C1", "B2"]

SLIDE_BULLETS = [
    ["Baho mezonga solishtirishdan chiqadi", "Umumiy taassurotga tayanmang", "Har mezonni alohida ko'ring"],
    ["Chegaraviy javob: ikki qo'shni daraja", "Tavsiflarni qayta o'qing", "Tanlovingizni asoslang"],
    ["Kalibrlash — umumiy standart", "Namunalar birgalikda tahlil qilinadi", "Tafovutlar muhokama qilinadi"],
    ["Izoh: kuchli va zaif jihatlar", "Aniq misol keltiring", "Yaxshilash yo'lini ko'rsating"],
]

LIVE_AGENDA = ("Mentor bilan onlayn uchrashuv: bo'lim bo'yicha savol-javob, chegaraviy namunalarni "
               "birgalikda tahlil qilish va uy vazifasi muhokamasi.")

CHECK_QUESTIONS = [
    {"kind": "single", "text": "O'qish jarayonida rivojlanishni qo'llab-quvvatlaydigan baholash turi qaysi?",
     "options": [("Formativ", True), ("Summativ", False), ("Saralash", False)],
     "explain": "Formativ baholash o'qish davomida qo'llaniladi va rivojlanishga yordam beradi."},
    {"kind": "multi", "text": "Ishonchli baholashning belgilarini tanlang.",
     "options": [("Aniq mezonlar", True), ("Kalibrlangan baholovchilar", True),
                 ("Birinchi taassurot", False), ("Tasodifiy ball", False)]},
    {"kind": "match", "text": "Atamani uning ma'nosi bilan moslashtiring.",
     "options": [("Validity", False, "Haqqoniylik"), ("Reliability", False, "Ishonchlilik"),
                 ("Rubric", False, "Baholash mezonlari jadvali")]},
    {"kind": "short", "text": "CEFR shkalasidagi eng yuqori daraja qaysi? (masalan: B1)", "answer": "C2"},
]

HOMEWORK_TEXT = "Namunani tinglang (o'qing), rubrika asosida baho qo'ying va bahoingizni har bir mezon bo'yicha 50–80 so'z bilan asoslang."

QUESTIONS = [
    ("Baholashning ishonchliligi (reliability) nimani anglatadi?", [
        "Turli baholovchilar bir javobga yaqin baho qo'yishini", "Topshiriq real hayotga mosligini",
        "Imtihon vaqtining yetarliligini", "Savollar sonining ko'pligini"]),
    ("Haqqoniylik (validity) qaysi holatda ta'minlanadi?", [
        "Topshiriq aynan o'lchanmoqchi bo'lgan ko'nikmani o'lchasa", "Barcha nomzodlar yuqori ball olsa",
        "Baholovchi tajribali bo'lsa", "Imtihon onlayn o'tkazilsa"]),
    ("Formativ baholashning asosiy maqsadi nima?", [
        "O'qish jarayonida rivojlanishni qo'llab-quvvatlash", "Yakuniy sertifikat berish",
        "Nomzodlarni saralash", "Reyting tuzish"]),
    ("Analitik shkalaning golistik shkaladan afzalligi nimada?", [
        "Har bir mezon bo'yicha alohida ma'lumot beradi", "Tezroq baholanadi",
        "Baholovchi tayyorgarligini talab qilmaydi", "Faqat bitta ball qo'yiladi"]),
    ("Halo effekti nima?", [
        "Bitta kuchli jihat boshqa mezonlar bahosiga ham ta'sir qilishi", "Barcha nomzodlarga o'rtacha baho qo'yish",
        "Juda qattiq baholash", "Vaqt yetmay qolishi"]),
    ("Kalibrlash sessiyasining maqsadi nima?", [
        "Baholovchilarni umumiy standartga moslashtirish", "Nomzodlarni imtihonga tayyorlash",
        "Yangi topshiriqlar yozish", "Natijalarni e'lon qilish"]),
    ("Band descriptor nima?", [
        "Muayyan darajadagi javobning tavsifi", "Imtihon jadvali",
        "Nomzodning shaxsiy ma'lumoti", "Topshiriq matni"]),
    ("Chegaraviy javobni baholashda to'g'ri yo'l qaysi?", [
        "Ikki qo'shni darajaning tavsifini solishtirib asoslash", "Doim yuqori darajani tanlash",
        "Doim past darajani tanlash", "Birinchi taassurotga tayanish"]),
    ("Inter-rater ishonchlilik qanday tekshiriladi?", [
        "Bir javobni bir necha baholovchi mustaqil baholab, natijalar solishtiriladi",
        "Bir baholovchi bir javobni bir marta baholaydi", "Nomzoddan so'rov olinadi", "Imtihon vaqti o'lchanadi"]),
    ("Markazga intilish (central tendency) xatosi nima?", [
        "Baholovchi ekstremal baholardan qochib, doim o'rtacha baho qo'yishi", "Faqat eng yuqori baho qo'yish",
        "Mezonlarni aralashtirib yuborish", "Yozuvni oxirigacha tinglamaslik"]),
    ("Konstruktiv izohda nima bo'lishi kerak?", [
        "Aniq kuchli va zaif jihatlar hamda yaxshilash yo'li", "Faqat yakuniy ball",
        "Nomzodning shaxsiyati haqida fikr", "Umumiy maqtov"]),
    ("Manfaatlar to'qnashuvi bo'lsa baholovchi nima qiladi?", [
        "Bu ishni baholashdan o'zini chetlatadi", "Odatdagidek baholaydi",
        "Yuqoriroq baho qo'yadi", "Nomzod bilan maslahatlashadi"]),
]

REVIEWS = [
    ("Nodira S.", 5, "Rubrikalar bilan ishlash bo'yicha amaliy mashqlar juda foydali bo'ldi. Endi chegaraviy javoblarni ishonch bilan baholayman."),
    ("Aziz M.", 4, "Mazmun yaxshi, jonli darslar ayniqsa qiziqarli. Ba'zi videolar biroz uzun."),
    ("Gulnora T.", 5, "Kalibrlash qismi kutganimdan ham yaxshi chiqdi. Hamkasblarga tavsiya qilaman."),
    ("Bekzod R.", 4, "Namunalarni baholab, ekspert bahosi bilan solishtirish — eng kuchli tomoni."),
    ("Shahlo Q.", 5, "Tushunarli tushuntirilgan, testlar mavzuni mustahkamlaydi."),
]
