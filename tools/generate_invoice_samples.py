"""Generate the fictional sample PDFs for FlowPilot 03 Invoice Processing.

Usage:
    python tools/generate_invoice_samples.py [output_dir]

Default output: projects/03-invoice-processing/sample-data/pdfs/

Files:
    sample-valid.pdf        text PDF, correct invoice (ABC Transport)
    sample-wrong-total.pdf  text PDF, gross != net + VAT
    sample-scan.pdf         image-only PDF (rendered, rotated, noisy) of a valid invoice
    sample-not-invoice.pdf  delivery note, no amounts / NIP / VAT (negative test)

All companies and numbers are fictional. NIPs have a valid checksum.
Needs: reportlab, pillow. Fonts: Arial from C:/Windows/Fonts (Polish characters).
"""
import io
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "projects" / "03-invoice-processing" / "sample-data" / "pdfs"
FONT_DIR = Path("C:/Windows/Fonts")
FONT_REG, FONT_BOLD = FONT_DIR / "arial.ttf", FONT_DIR / "arialbd.ttf"

NIP_WEIGHTS = [6, 5, 7, 2, 3, 4, 5, 6, 7]


def nip(first9: str) -> str:
    """Append the checksum digit to 9 digits. Raises if the checksum would be 10."""
    check = sum(int(d) * w for d, w in zip(first9, NIP_WEIGHTS)) % 11
    if check == 10:
        raise ValueError(f"{first9}: checksum 10, pick other digits")
    return first9 + str(check)


def fmt(amount: float) -> str:
    s = f"{amount:,.2f}"
    return s.replace(",", " ").replace(".", ",")


BUYER = ("XYZ Logistics Sp. z o.o.", "ul. Magazynowa 12, 02-495 Warszawa", nip("701112233"))


def invoice_ops(inv: dict) -> list:
    """Page as drawing operations: (x_mm, y_mm_from_top, text, size, bold)."""
    ops = [
        (20, 22, inv["seller"][0], 14, True),
        (20, 28, inv["seller"][1], 9, False),
        (20, 33, f"NIP: {inv['seller'][2]}", 9, False),
        (130, 22, "FAKTURA VAT", 16, True),
        (130, 29, f"Nr {inv['number']}", 10, True),
        (130, 36, f"Data wystawienia: {inv['date']}", 9, False),
        (130, 41, f"Data sprzedaży: {inv['date']}", 9, False),
        (130, 46, f"Termin płatności: {inv['due']}", 9, False),
        (130, 51, "Forma płatności: przelew", 9, False),
        (20, 62, "Sprzedawca", 9, True),
        (20, 67, inv["seller"][0], 9, False),
        (20, 72, inv["seller"][1], 9, False),
        (20, 77, f"NIP: {inv['seller'][2]}", 9, False),
        (110, 62, "Nabywca", 9, True),
        (110, 67, BUYER[0], 9, False),
        (110, 72, BUYER[1], 9, False),
        (110, 77, f"NIP: {BUYER[2]}", 9, False),
        (20, 92, "Lp.", 8, True),
        (30, 92, "Nazwa towaru / usługi", 8, True),
        (105, 92, "Ilość", 8, True),
        (120, 92, "Cena netto", 8, True),
        (145, 92, "VAT", 8, True),
        (162, 92, f"Wartość netto ({inv['currency']})", 8, True),
    ]
    y = 99
    for i, (name, qty, price) in enumerate(inv["items"], 1):
        ops += [
            (20, y, str(i), 8, False),
            (30, y, name, 8, False),
            (105, y, str(qty), 8, False),
            (120, y, fmt(price), 8, False),
            (145, y, f"{inv['rate']}%", 8, False),
            (162, y, fmt(qty * price), 8, False),
        ]
        y += 6
    y += 8
    ops += [
        (110, y, "Razem netto:", 9, False), (165, y, f"{fmt(inv['net'])} {inv['currency']}", 9, False),
        (110, y + 6, f"VAT {inv['rate']}%:", 9, False), (165, y + 6, f"{fmt(inv['vat'])} {inv['currency']}", 9, False),
        (110, y + 13, "Do zapłaty (brutto):", 10, True), (165, y + 13, f"{fmt(inv['gross'])} {inv['currency']}", 10, True),
        (20, y + 28, f"Rachunek: {inv['account']}", 9, False),
        (20, y + 34, f"Tytuł przelewu: {inv['number']}", 9, False),
        (20, 280, "Dokument fikcyjny, wygenerowany na potrzeby demo FlowPilot.", 7, False),
    ]
    return ops


def lines_for(inv: dict) -> list:
    n = len(inv["items"])
    return [(20, 88, 190, 88), (20, 94, 190, 94), (20, 95 + n * 6, 190, 95 + n * 6)]


def render_text_pdf(ops: list, lines: list, path: Path, title: str) -> None:
    pdfmetrics.registerFont(TTFont("Arial", str(FONT_REG)))
    pdfmetrics.registerFont(TTFont("Arial-Bold", str(FONT_BOLD)))
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(title)
    c.setAuthor("FlowPilot demo")
    h = A4[1]
    for x, y, text, size, bold in ops:
        c.setFont("Arial-Bold" if bold else "Arial", size)
        c.drawString(x * mm, h - y * mm, text)
    c.setLineWidth(0.5)
    for x1, y1, x2, y2 in lines:
        c.line(x1 * mm, h - y1 * mm, x2 * mm, h - y2 * mm)
    c.showPage()
    c.save()


def render_scan_pdf(ops: list, lines: list, path: Path, title: str, seed: int = 3) -> None:
    """Rasterize the page at 150 dpi, tilt it, add grain, embed as a JPEG. No text layer."""
    dpi = 150
    px = lambda v_mm: int(v_mm / 25.4 * dpi)  # noqa: E731
    w, h = px(210), px(297)
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    fonts = {}
    for x, y, text, size, bold in ops:
        key = (size, bold)
        if key not in fonts:
            fonts[key] = ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), int(size * dpi / 72))
        f = fonts[key]
        d.text((px(x), px(y) - f.getmetrics()[0]), text, fill=30, font=f)
    for x1, y1, x2, y2 in lines:
        d.line((px(x1), px(y1), px(x2), px(y2)), fill=60, width=2)
    img = img.rotate(0.8, resample=Image.BICUBIC, fillcolor=245)
    rnd = random.Random(seed)
    img = Image.blend(img, Image.new("L", (w, h), 235), 0.08)
    pix = img.load()
    for _ in range(w * h // 60):  # speckles
        pix[rnd.randrange(w), rnd.randrange(h)] = rnd.choice((150, 190, 210))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    buf.seek(0)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(title)
    c.drawImage(ImageReader(buf), 0, 0, width=A4[0], height=A4[1])
    c.showPage()
    c.save()


def invoice(number, date, due, seller, items, rate, account, currency="PLN", gross_override=None):
    net = round(sum(q * p for _, q, p in items), 2)
    vat = round(net * rate / 100, 2)
    gross = round(net + vat, 2) if gross_override is None else gross_override
    return dict(number=number, date=date, due=due, seller=seller, items=items, rate=rate,
                net=net, vat=vat, gross=gross, currency=currency, account=account)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)

    valid = invoice(
        "FV/2026/12/014", "2026-12-01", "2026-12-15",
        ("ABC Transport Sp. z o.o.", "ul. Kolejowa 7, 90-001 Łódź", nip("727401558")),
        [("Transport krajowy Łódź - Warszawa, 12.11.2026", 2, 850.00),
         ("Rozładunek i wniesienie towaru", 1, 700.00)],
        23, "PL 61 1090 1014 0000 0712 1981 2874",
    )
    wrong = invoice(
        "FV/12/0442/2026", "2026-12-03", "2026-12-17",
        ("Biuro Plus Hurtownia Sp. z o.o.", "ul. Papiernicza 3, 31-216 Kraków", nip("676230051")),
        [("Papier ksero A4 80g, karton 5 ryz", 30, 49.00),
         ("Segregator A4 75 mm", 100, 3.80)],
        23, "PL 27 1140 2004 0000 3002 0135 5387",
        gross_override=2257.50,  # correct would be 2275.50 (digits swapped)
    )
    scan = invoice(
        "12/2026/CAT", "2026-12-05", "2026-12-19",
        ("Zielony Talerz Catering s.c.", "ul. Ogrodowa 21, 61-821 Poznań", nip("778140223")),
        [("Catering na spotkanie zespołu, 16 osób", 16, 40.00)],
        8, "PL 83 1020 4027 0000 1702 0016 8932",
    )

    render_text_pdf(invoice_ops(valid), lines_for(valid), out / "sample-valid.pdf", "Faktura FV/2026/12/014")
    render_text_pdf(invoice_ops(wrong), lines_for(wrong), out / "sample-wrong-total.pdf", "Faktura FV/12/0442/2026")
    render_scan_pdf(invoice_ops(scan), lines_for(scan), out / "sample-scan.pdf", "Skan faktury")

    wz = [
        (20, 22, "ABC Transport Sp. z o.o.", 14, True),
        (20, 28, "ul. Kolejowa 7, 90-001 Łódź", 9, False),
        (120, 22, "WYDANIE ZEWNĘTRZNE (WZ)", 14, True),
        (120, 29, "Nr WZ/2026/12/0311", 10, True),
        (120, 36, "Data wydania: 2026-12-02", 9, False),
        (20, 50, f"Odbiorca: {BUYER[0]}, {BUYER[1]}", 9, False),
        (20, 64, "Lp.", 8, True), (30, 64, "Towar", 8, True), (140, 64, "Ilość", 8, True), (160, 64, "J.m.", 8, True),
        (20, 71, "1", 8, False), (30, 71, "Paleta EUR z kartonami (zamówienie ZAM-8841)", 8, False),
        (140, 71, "4", 8, False), (160, 71, "szt.", 8, False),
        (20, 77, "2", 8, False), (30, 77, "Folia stretch 23 mic", 8, False),
        (140, 77, "6", 8, False), (160, 77, "rol.", 8, False),
        (20, 95, "Wydał: ................................", 9, False),
        (110, 95, "Odebrał: ................................", 9, False),
        (20, 108, "Dokument magazynowy. Nie jest fakturą VAT.", 9, False),
        (20, 280, "Dokument fikcyjny, wygenerowany na potrzeby demo FlowPilot.", 7, False),
    ]
    render_text_pdf(wz, [(20, 60, 190, 60), (20, 66, 190, 66)], out / "sample-not-invoice.pdf", "WZ/2026/12/0311")

    for inv in (valid, wrong, scan):
        print(inv["number"], inv["seller"][0], inv["seller"][2], inv["net"], inv["rate"], inv["vat"], inv["gross"])
    for f in sorted(out.glob("*.pdf")):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    main()
