"""Sertifikat PDF — registration'dagi (`apps/certificates/services/pdf.py`) ko'rinish: o'sha fon, matn va
joylashuv. Farqi: imzo o'rnida QR (tekshirish sahifasiga), lavozim/F.I.Sh. Sozlamalardan, fayl xotirada yasaladi.
"""
import io
import textwrap
from pathlib import Path

from django.conf import settings
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT = "Arimo"
MONTHS = {1: "yanvar", 2: "fevral", 3: "mart", 4: "aprel", 5: "may", 6: "iyun", 7: "iyul", 8: "avgust",
          9: "sentabr", 10: "oktabr", 11: "noyabr", 12: "dekabr"}
ORGANIZATION = ("Bilim va malakalarni baholash agentligi huzuridagi",
                "Ilmiy-o'quv amaliy markazida jami {hours} soatlik")

if FONT not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont(FONT, str(ASSETS / "Arimo-Regular.ttf")))


def verify_url(code):
    """QR ichidagi manzil. Hozircha — registration'dagidek to'g'ridan-to'g'ri PDF fayl (foydalanuvchi, 2026-12-16):
    `BACKEND_URL/api/v1/certificates/verify/{code}/pdf`. Yagona tekshirish sahifasi bo'lganda — `.env` dagi
    `CERTIFICATE_VERIFY_URL` (`{code}` o'rniga kod qo'yiladi)."""
    template = settings.CERTIFICATE_VERIFY_URL or (
        f"{settings.BACKEND_URL.rstrip('/')}/api/v1/certificates/verify/{{code}}/pdf" if settings.BACKEND_URL
        else "{code}")
    return template.replace("{code}", code)


def _qr(data):
    import qrcode

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    buffer.seek(0)
    return ImageReader(buffer)


def date_range(start, end):
    """Registration'dagidek: "2026-yil 1-15 - dekabr kunlari" / "2026-yil 20-noyabr - 15-dekabr kunlari"."""
    if start.month == end.month and start.year == end.year:
        return f"{end.year}-yil {start.day}-{end.day} - {MONTHS[start.month]} kunlari"
    return f"{end.year}-yil {start.day}-{MONTHS[start.month]} - {end.day}-{MONTHS[end.month]} kunlari"


def render(certificate, signer_title="", signer_name=""):
    """PDF baytlari."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"{certificate.last_name} {certificate.first_name} — {certificate.display_number}")
    pdf.drawImage(ImageReader(str(ASSETS / "background.jpg")), 0, 10, 590, 820)

    def line(size, y, text, x=350):
        pdf.setFont(FONT, size)
        pdf.drawCentredString(x, y, text)

    line(30, 680, "O'zbekiston Respublikasi")
    line(20, 630, "Malaka oshirish haqida")
    line(30, 570, "SERTIFIKAT")
    line(25, 510, certificate.display_number)
    line(25, 450, f"{certificate.last_name} {certificate.first_name}")
    line(25, 425, certificate.middle_name)
    line(15, 380, date_range(certificate.starts_on, certificate.ends_on))
    line(15, 360, ORGANIZATION[0])
    line(15, 340, ORGANIZATION[1].format(hours=certificate.hours))
    segments = textwrap.wrap(certificate.course_title, width=68, break_long_words=False) or [""]
    for index, segment in enumerate(segments):
        line(15, 320 - index * 20, segment)
    line(15, 300 - (len(segments) - 1) * 20, "malaka oshirish kursini muvaffaqiyatli tamomladi.")

    if signer_title:
        line(10, 170, f"{signer_title}:", x=210)
    pdf.drawImage(_qr(verify_url(certificate.code)), 250, 145, 60, 60)      # imzo o'rnida
    if signer_name:
        line(14, 170, signer_name, x=380)

    line(10, 120, "Sana", x=210)
    line(14, 120, certificate.issued_on.strftime("%d.%m.%Y"), x=290)
    pdf.line(225, 115, 330, 115)
    line(10, 120, "Qayd raqami", x=395)
    line(14, 120, str(certificate.register_number), x=475)
    pdf.line(440, 115, 510, 115)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
