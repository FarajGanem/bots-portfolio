# Invoice bot

Reads supplier invoices from PDFs, scans and photos, checks them, and writes an Excel report that says which ones are ready to pay and which need a second look.

![Twelve sample invoices are read one by one. Each gets the status Ready, Review or Stop, with the reason](demo.gif)

*Real output of the offline mode on the sample invoices. All companies, amounts and bank accounts are invented.*

## The problem

Typing invoices into a spreadsheet is slow, and the expensive mistakes are easy to miss: an invoice that arrives twice, a total that does not add up, or a fraudster's bank account on an invoice that looks familiar. This bot reads the invoice and then checks it the way a careful bookkeeper would.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[PDF, scan<br>or photo] --> B[Claude copies<br>what is printed]
    B --> C[Code checks sums, dates,<br>supplier and history]
    C --> D[Ready]
    C --> E[Review]
    C --> F[Stop]
    D & E & F --> G[Excel report<br>with reasons]
```

- **AI reads, code decides.** Claude only copies the printed values. Every decision comes from [plain Python rules](src/invoice_bot/checks.py), so the same invoice always gets the same verdict and a hidden "approve this invoice" text has no effect.
- **The reading is checked too.** For PDFs with text, the number, bank account, tax and total must appear in the file itself, so an invented value is reported.
- **Exact amounts.** Money is stored as decimals, never as floating point.
- **It never pays or approves.** A person makes that decision.

### What it checks

| Status | Reasons |
|---|---|
| **Stop** | Duplicate invoice, even if the number is written differently. Sums that do not add up. A bank account that differs from the one on file. A supplier name that imitates a known one. An invalid IBAN. Not an invoice |
| **Review** | New supplier. Missing values. Unusual tax rate, currency or amount. Old, future or impossible dates. Over the approval limit. Credit note. Anything the reader was unsure about |

## Try it in two minutes

You need Python 3.11 or later. No keys are needed for the offline mode. To read the two scans offline, also install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html).

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/invoice-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
invoice-bot --offline --today 2026-12-01 read sample-data/invoices
```

Open `output/invoices.xlsx` to see the report. To use Claude, copy `.env.example` to `.env`, add your `ANTHROPIC_API_KEY` and leave out `--offline`. The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) explains how to set up your own suppliers and limits.

## Test results

Offline mode finds values by their labels, so it depends on the layout. Two sets of samples show the difference:

| Values read correctly | Offline mode | With Claude |
|---|---|---|
| 12 invoices in 3 layouts the parser was written for, 2 of them scans | 108 of 108 | 108 of 108 |
| 4 invoices in layouts it had never seen | 18 of 36 | **36 of 36** |

- The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. The first try crashed on dates such as 02.11.2026, which no simulated reply had shown. The numbers are from after the fix.
- All 7 invoices with a planted problem were flagged in both modes, and the 3 clean PDFs came out as Ready.
- A scan has no text layer to check the reading against, so scans always go to a person, in both modes. With Claude, both were read correctly.
- Offline, none of the 4 badly read invoices came out as Ready. Missing or inconsistent values sent all of them to a person.
- On one scan, offline OCR read a unit price of 17.25 as 1725. The line check caught it.

Reading unfamiliar layouts is what Claude is for. All 4 went to Review, because their suppliers are not on the list.

**What has been tested, and what has not.** The automated tests cover every check, damaged files, the Excel report and the command line. The Claude side runs through the official SDK with simulated responses. The samples above were also read by the live model. Real supplier invoices have not been tried.

```bash
pip install -e ".[dev]"
pytest
invoice-bot --offline eval sample-data/unseen sample-data/expected-unseen.json
```

## Project layout

| Path | What it does |
|---|---|
| `src/invoice_bot/extract.py` | Reads files with Claude, or offline with the text layer and Tesseract |
| `src/invoice_bot/text_parser.py` | Finds fields by label in offline mode |
| `src/invoice_bot/checks.py` | All rules and the final status |
| `src/invoice_bot/pipeline.py`, `ledger.py` | Reads new files once and remembers them in SQLite |
| `src/invoice_bot/report.py` | Excel report |
| `src/invoice_bot/evaluate.py` | Accuracy per field |
| `src/invoice_bot/status.py`, `bot.toml` | Connection to the [control center](../control-center/) |
| `sample-data/` | Invented invoices, the scripts that draw them, suppliers and settings |
