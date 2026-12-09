"""Certificate PDF with a QR code that links to the public verification page.

If app/assets/certificate_template.pdf exists (EduFellow Hub's own design), the participant's name,
certificate ID, date and QR code are printed on top of it. Otherwise a built-in design is drawn."""
from datetime import datetime
from io import BytesIO
from typing import Optional

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .config import BASE_DIR, settings
import logging
logging.getLogger("pypdf").setLevel(logging.ERROR)  # Canva exports trip a harmless "object count" warning

ASSETS = BASE_DIR / "app" / "assets"
FONTS = ASSETS / "fonts"

NAVY = HexColor("#1f2a5a")
BLUE = HexColor("#2c4fa3")
GOLD = HexColor("#b8892b")
INK = HexColor("#2b2b2b")
MUTED = HexColor("#6b6b6b")
PAPER = HexColor("#fffdf7")

_name_font: Optional[str] = None


def _font_for_names() -> str:
    """Use CERT_FONT_PATH (any .ttf) for the participant's name if set, else a built-in serif."""
    global _name_font
    if _name_font:
        return _name_font
    _name_font = "Times-BoldItalic"
    if settings.CERT_FONT_PATH:
        try:
            pdfmetrics.registerFont(TTFont("CertName", settings.CERT_FONT_PATH))
            _name_font = "CertName"
        except Exception:
            pass
    return _name_font


# ---------------------------------------------------------------- Marathi (Devanagari) names
# Names typed in Marathi are printed in Marathi, exactly as typed. Devanagari needs "shaping" (joining
# letters such as प्र, ज्ञ, श्र), done with HarfBuzz through reportlab's shapeStr. A name that mixes
# scripts is drawn in runs: Devanagari parts in the Marathi font, everything else in the Latin font.

def _is_deva(ch: str) -> bool:
    o = ord(ch)
    return 0x0900 <= o <= 0x097F or 0xA8E0 <= o <= 0xA8FF or o in (0x200C, 0x200D)


def has_devanagari(text: str) -> bool:
    return any(_is_deva(ch) for ch in text)


def _deva_font() -> Optional[str]:
    try:
        import uharfbuzz  # noqa: F401  (needed for shaping)
    except Exception:
        return None
    return _register("TiroMr", "TiroDevanagariMarathi-Regular.ttf", "")


def _runs(text: str):
    """Split text into (is_devanagari, chunk) runs; spaces stay with the run they sit in."""
    runs = []
    for ch in text:
        kind = runs[-1][0] if (ch == " " and runs) else _is_deva(ch)
        if runs and runs[-1][0] == kind:
            runs[-1][1] += ch
        else:
            runs.append([kind, ch])
    return runs


def _run_pieces(text: str, latin_font: str, deva_font: str, size: float):
    from reportlab.pdfbase.ttfonts import shapeStr
    pieces = []
    for is_deva, chunk in _runs(text):
        if is_deva:
            shaped = shapeStr(chunk, deva_font, size, force=True)
            width = sum(g.x_advance for g in shaped.__shapeData__) * size / 1000
            pieces.append((deva_font, shaped, width))
        else:
            pieces.append((latin_font, chunk, pdfmetrics.stringWidth(chunk, latin_font, size)))
    return pieces


def draw_name(c, name: str, cx: float, y: float, latin_font: str, size: float, max_width: float,
              color, min_size: float = 18) -> bool:
    """Draw a Devanagari (or mixed) name centred at cx. Returns False if Marathi shaping is unavailable."""
    deva = _deva_font()
    if not deva:
        return False
    while True:
        pieces = _run_pieces(name, latin_font, deva, size)
        total = sum(p[2] for p in pieces)
        if total <= max_width or size <= min_size:
            break
        size -= 1
    x = cx - total / 2
    c.saveState()
    c.setFillColor(color)
    for font, text, width in pieces:
        c.setFont(font, size)
        c.drawString(x, y, text)
        x += width
    c.restoreState()
    return True



def _fit(c: canvas.Canvas, text: str, font: str, size: float, max_width: float, min_size: float = 12) -> float:
    while size > min_size and c.stringWidth(text, font, size) > max_width:
        size -= 1
    return size


def _centered(c, text, y, font, size, color, max_width=None, w=0.0):
    if max_width:
        size = _fit(c, text, font, size, max_width)
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawCentredString(w / 2, y, text)


def _register(name: str, file: str, fallback: str) -> str:
    try:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
        return name
    except Exception:
        return fallback


def _qr(c, url: str, x: float, y: float, size: float, color=NAVY) -> None:
    """Draw the QR code as crisp vector squares (sharp at any zoom or print size)."""
    from reportlab.graphics.barcode import qrencoder
    for version in range(1, 41):  # smallest version that fits the URL
        try:
            qr = qrencoder.QRCode(version, qrencoder.QRErrorCorrectLevel.M)
            qr.addData(url)
            qr.make()
            break
        except Exception:
            continue
    n = qr.getModuleCount()
    cell = size / n
    c.saveState()
    c.setFillColor(color)
    for r in range(n):
        for col in range(n):
            if qr.isDark(r, col):
                # tiny overlap avoids hairline gaps between modules in some PDF viewers
                c.rect(x + col * cell, y + (n - 1 - r) * cell, cell + 0.05, cell + 0.05, stroke=0, fill=1)
    c.restoreState()


def _template_path():
    p = settings.CERT_TEMPLATE_PATH or str(ASSETS / "certificate_template.pdf")
    from pathlib import Path
    return Path(p) if p and Path(p).exists() else None


_template_cache: dict = {}


def _template_bytes(template) -> bytes:
    key = (str(template), template.stat().st_mtime)
    if key not in _template_cache:
        _template_cache.clear()
        _template_cache[key] = template.read_bytes()
    return _template_cache[key]


def _render_on_template(template, *, name, percent, score, max_score, issued_at, certificate_id) -> bytes:
    """Stamp the name, QR and ID onto the NGO's design. The design's own images and text are copied
    byte for byte (no recompression), so print quality is exactly that of the template.
    Positions are fractions of the trim box (the finished A4 area), so print exports with bleed and
    crop marks line up the same as plain exports."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject

    writer = PdfWriter(clone_from=BytesIO(_template_bytes(template)))
    page = writer.pages[0]
    box = page.trimbox  # equals the media box when the file has no bleed
    x0, y0, w, h = float(box.left), float(box.bottom), float(box.width), float(box.height)
    pw, ph = float(page.mediabox.right), float(page.mediabox.top)

    small = _register("PoppinsR", "Poppins-Regular.ttf", "Helvetica")
    medium = _register("PoppinsM", "Poppins-Medium.ttf", "Helvetica-Bold")
    buf = BytesIO()
    # initialFontName avoids a reference to a non-embedded standard font (print shops flag those)
    c = canvas.Canvas(buf, pagesize=(pw, ph), initialFontName=small, initialFontSize=8, pageCompression=1)
    c.translate(x0, y0)
    name_font = _font_for_names()
    if name_font == "Times-BoldItalic":
        name_font = _register("CrimsonSBI", "CrimsonText-SemiBoldItalic.ttf", "Times-BoldItalic")

    # Name: centred between "proudly presented to" and the horizontal line, with slightly wider word gaps
    if has_devanagari(name) and draw_name(c, name, w / 2, h * settings.CERT_NAME_Y, name_font, 46, w * 0.56, NAVY):
        pass  # Marathi name drawn, shaped
    else:
        _draw_latin_name(c, name, name_font, w, h)

    if settings.CERT_SHOW_SCORE:
        c.setFont(medium, 11)
        c.setFillColor(NAVY)
        c.drawCentredString(w / 2, h * 0.255, f"Score: {score:g} / {max_score:g}  ({percent:g}%)")

    # Bottom-right: QR code + certificate ID + date (white area inside the frame)
    right = w * 0.958
    qr_size = 56
    verify_url = f"{settings.BASE_URL}/verify/{certificate_id}"
    _qr(c, verify_url, right - qr_size, h * 0.088, qr_size)
    c.setFillColor(MUTED)
    c.setFont(small, 6.8)
    c.drawRightString(right, h * 0.073, f"Certificate ID: {certificate_id}")
    c.drawRightString(right, h * 0.058, f"Issued: {datetime.fromtimestamp(issued_at):%d %b %Y}  |  Scan to verify")
    c.showPage()
    c.save()

    page.merge_page(PdfReader(BytesIO(buf.getvalue())).pages[0])
    if not settings.CERT_KEEP_BLEED:  # show the finished A4 design, without bleed and crop marks
        trim = RectangleObject([x0, y0, x0 + w, y0 + h])
        page.mediabox = trim
        page.cropbox = trim
        page.bleedbox = trim
        page.artbox = trim
    writer.add_metadata({"/Title": f"Certificate - {name}", "/Author": settings.ORG_NAME})
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _draw_latin_name(c, name: str, name_font: str, w: float, h: float) -> None:
    """Latin-script name, slightly wider word gaps."""
    size = _fit(c, name, name_font, 44, w * 0.56, 18)
    word_space = size * 0.12
    width = c.stringWidth(name, name_font, size) + word_space * name.count(" ")
    c.saveState()  # keep the wider word spacing to the name only
    t = c.beginText((w - width) / 2, h * settings.CERT_NAME_Y)
    t.setFont(name_font, size)
    t.setFillColor(NAVY)
    t.setWordSpace(word_space)
    t.textLine(name)
    c.drawText(t)
    c.restoreState()


def render_certificate(*, name: str, exam_title: str, event_name: str, percent: float, score: float,
                       max_score: float, passed: bool, issued_at: float, certificate_id: str) -> bytes:
    if name.islower() or name.isupper():  # "priya patil" / "PRIYA PATIL" -> "Priya Patil"
        name = name.title()
    template = _template_path()
    if template:
        return _render_on_template(template, name=name, percent=percent, score=score, max_score=max_score,
                                   issued_at=issued_at, certificate_id=certificate_id)
    buf = BytesIO()
    w, h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"Certificate - {name}")
    c.setAuthor(settings.ORG_NAME)

    # Background and borders
    c.setFillColor(PAPER)
    c.rect(0, 0, w, h, stroke=0, fill=1)
    c.setStrokeColor(NAVY)
    c.setLineWidth(10)
    c.rect(22, 22, w - 44, h - 44)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.6)
    c.rect(38, 38, w - 76, h - 76)
    c.setLineWidth(0.6)
    c.rect(44, 44, w - 88, h - 88)
    for x, y in [(44, 44), (w - 44, 44), (44, h - 44), (w - 44, h - 44)]:  # corner diamonds
        p = c.beginPath()
        p.moveTo(x, y - 9); p.lineTo(x + 9, y); p.lineTo(x, y + 9); p.lineTo(x - 9, y); p.close()
        c.setFillColor(GOLD)
        c.drawPath(p, stroke=0, fill=1)

    # Header
    org = settings.ORG_NAME.upper()
    c.setFont("Helvetica-Bold", 15)
    c.setFillColor(NAVY)
    c.drawCentredString(w / 2, h - 92, " ".join(org))  # letter-spaced

    kind = "ACHIEVEMENT" if passed else "PARTICIPATION"
    _centered(c, "CERTIFICATE", h - 150, "Times-Bold", 46, NAVY, w=w)
    _centered(c, f"OF {kind}", h - 178, "Helvetica", 15, GOLD, w=w)

    _centered(c, "This is to certify that", h - 222, "Times-Italic", 16, MUTED, w=w)

    name_font = _font_for_names()
    if not (has_devanagari(name) and draw_name(c, name, w / 2, h - 270, name_font, 40, w - 220, INK)):
        _centered(c, name, h - 270, name_font, 40, INK, max_width=w - 220, w=w)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(w / 2 - 200, h - 284, w / 2 + 200, h - 284)

    verb = "has successfully passed" if passed else "has participated in"
    _centered(c, verb, h - 314, "Times-Roman", 16, INK, w=w)
    _centered(c, exam_title, h - 344, "Times-Bold", 22, BLUE, max_width=w - 200, w=w)
    if event_name:
        _centered(c, event_name, h - 368, "Times-Italic", 14, MUTED, max_width=w - 220, w=w)

    score_txt = f"with a score of {percent:g}%  ({score:g} / {max_score:g})"
    _centered(c, score_txt, h - (396 if event_name else 378), "Helvetica-Bold", 14, NAVY, w=w)

    # Footer: date (left), QR (centre), signature (right)
    base_y = 112
    date_txt = datetime.fromtimestamp(issued_at).strftime("%d %B %Y")
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    for cx, top, label in [(200, date_txt, "Date of issue"), (w - 200, "", settings.CERT_SIGNATORY)]:
        c.line(cx - 95, base_y, cx + 95, base_y)
        if top:
            c.setFont("Helvetica", 13)
            c.setFillColor(INK)
            c.drawCentredString(cx, base_y + 8, top)
        c.setFont("Helvetica", 10)
        c.setFillColor(MUTED)
        c.drawCentredString(cx, base_y - 15, label)
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(NAVY)
    c.drawCentredString(w - 200, base_y - 28, settings.ORG_NAME)

    verify_url = f"{settings.BASE_URL}/verify/{certificate_id}"
    _qr(c, verify_url, w / 2 - 39, 70, 78)

    c.setFont("Helvetica", 8.5)
    c.setFillColor(MUTED)
    c.drawCentredString(w / 2, 58, f"Certificate ID: {certificate_id}   |   Verify: {verify_url}")

    c.showPage()
    c.save()
    return buf.getvalue()
