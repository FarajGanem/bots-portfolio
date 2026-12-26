"""Write the Excel workbook that a bookkeeper works from."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .checks import Finding, Record, status

COLORS = {"Ready": "D9F0DD", "Accepted": "DCE8F5", "Review": "FFF0C7", "Stop": "F9D4D0"}
MONEY = "#,##0.00"


@dataclass(frozen=True)
class Result:
    record: Record
    findings: list[Finding]
    accepted: frozenset[str] = frozenset()

    @property
    def status(self) -> str:
        return status(self.findings, self.accepted)


def _put(sheet: Worksheet, row: int, column: int, value) -> Cell:
    cell = sheet.cell(row, column)
    cell.value = value
    if isinstance(value, str):
        # Text from an invoice must never run as a formula.
        cell.data_type = "s"
    cell.alignment = Alignment(vertical="top", wrap_text=isinstance(value, str))
    return cell


def _table(sheet: Worksheet, columns: dict[str, int], rows: Sequence[Sequence]) -> None:
    for index, (title, width) in enumerate(columns.items(), 1):
        cell = _put(sheet, 1, index, title)
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2B4C6F")
        sheet.column_dimensions[get_column_letter(index)].width = width
    for number, row in enumerate(rows, 2):
        for index, value in enumerate(row, 1):
            cell = _put(sheet, number, index, value)
            if not isinstance(value, str | int) and hasattr(value, "quantize"):
                cell.number_format = MONEY
            elif hasattr(value, "isoformat"):
                cell.number_format = "yyyy-mm-dd"
            if value in COLORS:
                cell.fill = PatternFill("solid", fgColor=COLORS[value])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def write_report(path: Path, results: Sequence[Result], unread: dict[str, str]) -> None:
    order = {"Stop": 0, "Review": 1, "Ready": 2, "Accepted": 3}
    results = sorted(results, key=lambda r: order[r.status])
    book = Workbook()
    invoices = book.active
    invoices.title = "Invoices"
    _table(
        invoices,
        {
            "Status": 10,
            "Why": 60,
            "Supplier": 26,
            "Number": 16,
            "Date": 12,
            "Due": 12,
            "Currency": 10,
            "Subtotal": 12,
            "Tax": 11,
            "Total": 12,
            "IBAN": 28,
            "File": 28,
        },
        [
            (
                r.status,
                "\n".join(f.message for f in r.findings),
                r.record.invoice.supplier,
                r.record.invoice.number,
                r.record.invoice.date,
                r.record.invoice.due_date,
                r.record.invoice.currency,
                r.record.invoice.subtotal,
                r.record.invoice.tax,
                r.record.invoice.total,
                r.record.invoice.iban,
                r.record.file,
            )
            for r in results
        ],
    )
    _table(
        book.create_sheet("Lines"),
        {"File": 28, "Description": 40, "Quantity": 10, "Unit price": 12, "Amount": 12},
        [
            (r.record.file, line.description, line.quantity, line.unit_price, line.amount)
            for r in results
            for line in r.record.invoice.lines
        ],
    )
    if unread:
        _table(
            book.create_sheet("Could not read"), {"File": 32, "Reason": 70}, list(unread.items())
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
