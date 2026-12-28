# Invoice bot: user guide

[עברית](USER_GUIDE.he.md)

## Set it up for your company

1. **Copy `sample-data/settings.toml`** to your own folder and set the company name, approval limit, usual tax rates and date order.
2. **Fill in `suppliers.csv`** next to it, with the columns `name, tax_id, iban, currency`. Take bank accounts from a contract or a confirmed phone call, not from an invoice, because the bot treats this list as the truth.
3. **Add a Claude API key** to `.env` as `ANTHROPIC_API_KEY`. An OpenRouter key works too, as `OPENROUTER_API_KEY`.
4. **Run it:**

```bash
invoice-bot --settings my-company/settings.toml read my-company/invoices
```

## Daily use

| Command | What it does |
|---|---|
| `invoice-bot read FOLDER` | Reads new and changed files, then writes `output/invoices.xlsx` |
| `invoice-bot watch FOLDER` | Does the same whenever a file is added |
| `invoice-bot fix FILE total=272.40` | Corrects a value that was read wrong and checks again |
| `invoice-bot accept FILE` | Marks a flagged invoice as checked by a person |

Options such as `--settings` go before the command. `FILE` is the name in the report's File column.

- Files are read once. Moving a file to a subfolder such as `paid/` is fine.
- Checks run again on every invoice each time, so an update to `suppliers.csv` takes effect on the next run without reading the files again.
- An accepted invoice opens again if a new problem appears.
- Close the report in Excel before you run a command.

### When the bank account differs

Call the supplier on a phone number you already had, not one printed on the invoice. If the change is real, update `suppliers.csv`.

## What it can do

- Read PDF, JPG, PNG, WebP and TIFF files up to 20 MB, and PDFs up to 20 pages.
- Understand amounts such as `1,234.50` and `1.234,50`.
- Continue when one file is damaged. Such files are listed on the sheet "Could not read".

## What it cannot do

- **Pay, approve or post to accounting software.** The result is an Excel file.
- **Match purchase orders or deliveries.** It reads the order number but has nothing to compare it with.
- **Split a file that holds several invoices.** Claude mode flags such a file. Save each invoice on its own.
- **Prove that an invoice is genuine.** A fake with correct sums from a supplier that is not on your list is only marked "new supplier".
- **Find duplicates of invoices it never saw.** Read your recent invoices once at the start, so it has a history to compare with.
- **Correct a line item.** `fix` changes the header values only. Compare the line with the original and use `accept`.
- **Read HEIC photos, Word files or password-protected PDFs.** Convert them to PDF or JPG first.

### Offline mode

Without an API key the bot looks for English labels such as "Invoice no" and "Total due". It read every value in the layouts it was written for, but only half of the values in four unfamiliar layouts, and it does not know labels in other languages. Unclear invoices go to Review or Stop. Scans need Tesseract and are always marked for review.

## Privacy and cost

- With Claude on, each invoice file is sent to the Claude API. The default model, Claude Opus 5.6, needs 30-day data retention at Anthropic.
- The values are stored unencrypted in `output/ledger.db`. Keep the `output` folder private.
- Each file is one paid API call. Running the checks again costs nothing. You can choose a cheaper model with `INVOICE_BOT_MODEL`.

## Check it before you rely on it

Put 20 or more of your own invoices in a folder, write their correct values in the format of `sample-data/expected.json` and run:

```bash
invoice-bot eval my-invoices my-expected.json
```

## Troubleshooting

| You see | Do this |
|---|---|
| `reading scans offline needs Tesseract` | Install Tesseract, or add an API key |
| `the Claude API rejected the key` | Create a new key and run the command again. Only the failed files are read |
| `Close ... in Excel` | Close the report and run the command again |
| Every invoice is marked "unusual tax rate" | Add your rates to `tax_rates` |
