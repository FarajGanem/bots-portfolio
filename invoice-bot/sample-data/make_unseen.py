"""Create four invoices in layouts the offline parser was not written for.

They measure how reading holds up on new suppliers. All names and numbers are invented.
"""

from __future__ import annotations

import json
from pathlib import Path

from make_samples import HEIGHT, WIDTH, iban
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
A, B, C, D = (iban(f"2000000000000{n}") for n in range(1, 5))

# Each text item is (x, y, size, text), measured from the top left corner.
PAGES = {
    "bill-of-services.pdf": [
        (50, 60, 16, "Quillmark Print House"), (400, 60, 12, "Bill No. Q-5521"),
        (400, 78, 10, "Billed on 12 Oct 2026"), (400, 94, 10, "Please pay before 11 Nov 2026"),
        (50, 180, 10, "2 x Banner stand"), (480, 180, 10, "£180.00"),
        (50, 198, 10, "500 x Flyer A5"), (480, 198, 10, "£45.00"),
        (50, 240, 10, "Total before VAT"), (480, 240, 10, "£225.00"),
        (50, 256, 10, "VAT at 20%"), (480, 256, 10, "£45.00"),
        (50, 276, 12, "Balance due"), (480, 276, 12, "£270.00"),
        (50, 700, 9, f"Bank account (IBAN): {A}"),
    ],
    "amount-first.pdf": [
        (50, 50, 9, "INVOICE"), (50, 80, 20, "Amount due: £1,260.00"),
        (50, 110, 10, "Fernway Couriers"), (300, 110, 10, "Ref: FW/26/0098"),
        (300, 126, 10, "Invoice date"), (420, 126, 10, "2026-10-19"),
        (300, 142, 10, "Due date"), (420, 142, 10, "2026-11-18"),
        (50, 200, 10, "Qty"), (100, 200, 10, "Item"), (380, 200, 10, "Price"),
        (480, 200, 10, "Sum"),
        (50, 220, 10, "14"), (100, 220, 10, "Same-day van"), (380, 220, 10, "75.00"),
        (480, 220, 10, "1,050.00"),
        (380, 260, 10, "Net"), (480, 260, 10, "1,050.00"),
        (380, 276, 10, "VAT"), (480, 276, 10, "210.00"),
        (50, 690, 9, f"IBAN: {B}"),
    ],
    "german.pdf": [
        (50, 60, 15, "Kupferberg Leuchten GmbH"), (50, 110, 14, "Rechnung"),
        (50, 130, 10, "Rechnungsnummer: 2026-0713"), (300, 130, 10, "Rechnungsdatum: 21.10.2026"),
        (300, 146, 10, "Zahlbar bis: 20.11.2026"),
        (50, 190, 10, "Tischleuchte Kupfer"), (300, 190, 10, "6"), (380, 190, 10, "89,00"),
        (480, 190, 10, "534,00"),
        (300, 230, 10, "Zwischensumme"), (480, 230, 10, "534,00 €"),
        (300, 246, 10, "USt. 20 %"), (480, 246, 10, "106,80 €"),
        (300, 264, 11, "Gesamtbetrag"), (480, 264, 11, "640,80 €"),
        (50, 700, 9, f"IBAN: {C}"),
    ],
    "statement-style.pdf": [
        (50, 60, 14, "Millbrook Cleaning Services"), (50, 80, 9, "Tax invoice / statement"),
        (50, 110, 10, "Invoice no."), (150, 110, 10, "Date"), (250, 110, 10, "Terms"),
        (50, 126, 10, "MC3307"), (150, 126, 10, "26/10/2026"), (250, 126, 10, "30 days"),
        (50, 170, 10, "Showroom cleaning, October"), (420, 170, 10, "9 visits"),
        (490, 170, 10, "£540.00"),
        (50, 188, 10, "Window cleaning"), (420, 188, 10, "1 visit"), (490, 188, 10, "£95.00"),
        (350, 230, 10, "Subtotal"), (490, 230, 10, "£635.00"),
        (350, 246, 10, "VAT 20%"), (490, 246, 10, "£127.00"),
        (350, 264, 11, "Total"), (490, 264, 11, "£762.00"),
        (50, 700, 9, f"IBAN {D}"),
    ],
}  # fmt: skip

FIELDS = (
    "supplier", "number", "date", "currency", "iban", "lines", "subtotal", "tax", "total",
)  # fmt: skip
EXPECTED = {
    "bill-of-services.pdf": (
        "Quillmark Print House", "Q-5521", "2026-10-12", "GBP", A, 2, "225.00", "45.00", "270.00",
    ),
    "amount-first.pdf": (
        "Fernway Couriers", "FW/26/0098", "2026-10-19", "GBP", B, 1, "1050.00", "210.00", "1260.00",
    ),
    "german.pdf": (
        "Kupferberg Leuchten GmbH", "2026-0713", "2026-10-21", "EUR", C, 1, "534.00", "106.80",
        "640.80",
    ),
    "statement-style.pdf": (
        "Millbrook Cleaning Services", "MC3307", "2026-10-26", "GBP", D, 2, "635.00", "127.00",
        "762.00",
    ),
}  # fmt: skip


def main() -> None:
    folder = HERE / "unseen"
    folder.mkdir(exist_ok=True)
    for file, items in PAGES.items():
        page = canvas.Canvas(str(folder / file), pagesize=(WIDTH, HEIGHT), invariant=1)
        for x, y, size, text in items:
            page.setFont("Helvetica", size)
            page.drawString(x, HEIGHT - y, text)
        page.save()
    expected = {file: dict(zip(FIELDS, row, strict=True)) for file, row in EXPECTED.items()}
    text = json.dumps(expected, indent=2, ensure_ascii=False) + "\n"
    (HERE / "expected-unseen.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
