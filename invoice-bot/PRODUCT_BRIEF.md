# Invoice bot: product brief

Reads supplier invoices, checks them and says which are ready to pay and which need a second look.

- **Stage:** Working prototype, tried on invented invoices only.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

Typing invoices into a spreadsheet takes time, but the typing is not the expensive part. The expensive part is paying twice, paying a wrong total, or paying a criminal who changed the bank account. Fraud through business email, which includes fake payment details, cost victims a reported [3 billion dollars in 2025](https://www.securityweek.com/fbi-cybercrime-losses-neared-21-billion-in-2025/amp/) according to the FBI.

These mistakes are easy to miss precisely because most invoices are fine. **The product has to save time on the ordinary invoice and slow a person down on the dangerous one.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Bookkeeper in a small company | Less typing, and a short list of invoices that need attention | Invoices arrive as files, and a report in Excel fits their work |
| Owner who approves payments | A reason for every warning, in plain words | They read the reason before they accept |
| Supplier | To be paid on time | Not a user, but harmed by false alarms |

It fits companies without purchasing software. A company that matches invoices to purchase orders needs a larger system.

## Scope

**Included:** PDFs, scans and photos, checks of sums, duplicates, suppliers, bank accounts and dates, corrections by a person, and an Excel report.

**Left out on purpose:**

- **Paying and approving.** The bot prepares a decision. A person makes it.
- **Posting to accounting software.** Every system is different, and a wrong entry is harder to undo than a wrong row in Excel.
- **Matching purchase orders and deliveries.** The bot has nothing to compare them with.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| Claude copies the values, and plain rules decide | The same values always get the same verdict, and "approve this invoice" hidden in a file has no effect | Every new kind of problem needs a new rule |
| Three results: Ready, Review and Stop | A new supplier and a changed bank account should not look equally serious | The border between Review and Stop is a judgement |
| Values are compared with the PDF's own text | It catches a number that the model made up | It does not work for scans and photos, so these always go to a person |
| The supplier list is filled in by a person and never learned from invoices | A bot that learns bank accounts from invoices would learn the criminal's account too | Work at the start, and each real change is entered by hand |
| Accepting an invoice covers only the warnings shown at that moment | A new problem must not hide behind an old approval | Some invoices are looked at twice |

## Success metrics

**Main metric:** minutes of human work per invoice, from arrival to a payment decision.

**Limit that must hold:** no invoice with a wrong value or a known problem is marked Ready. A false alarm costs a minute, while a wrong Ready can cost the whole amount.

### Before launch

Measured with `invoice-bot eval` and the [sample invoices](sample-data/invoices/). The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Badly read invoices marked Ready, unfamiliar layouts | 0 | 0 of 4 | 0, all 4 were read correctly |
| Values read correctly, unfamiliar layouts | at least 34 of 36 | 18 of 36 | 36 of 36 |
| Values read correctly, familiar layouts | 108 of 108 | 108 of 108 | 108 of 108 |
| Invoices with a planted problem that were flagged | 7 of 7 | 7 of 7 | 7 of 7 |
| Scans sent to a person | 2 of 2 | 2 of 2 | 2 of 2 |
| Clean invoices marked Ready | 3 of 3 | 3 of 3 | 3 of 3 |

The Claude results come from one accuracy run with Claude Opus 5.6 on 28 December 2026. The Ready and Review results are from a second run that day, after the change described below. The test set is small and was written for this project, so read them as a first signal and not as a promise.

**The first run changed the product.** Claude read both scans correctly, and they came out as Ready without anyone looking. A scan has no text to compare with, so a misread amount that still adds up could have passed in the same way. Now every scan or photo goes to Review, in both modes.

Sixteen invoices, drawn for this project, show that the checks work. They do not show how often real invoices are read correctly.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Share of invoices that come out Ready | Yes, from the report |
| Share of warnings that were real | No. An accepted warning is stored, but not whether it was a false alarm |
| Values corrected by a person | No. A correction replaces the value and keeps no history |
| Minutes per invoice | No, this needs a timed comparison with today's process |

## Launch plan

1. **History.** Read the last months of paid invoices. This fills the duplicate check and shows how many warnings appear on invoices that were fine.
2. **Side by side.** The bookkeeper works as before, and the results are compared. Continue after 100 invoices without a wrong Ready.
3. **Report first.** The bookkeeper starts from the report, opens every Stop and Review, and checks a sample of the Ready ones.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| Too many warnings, so people accept without looking | Each warning gives its reason, and Stop is kept separate | The number of false alarms on real invoices is unknown |
| A changed bank account is "confirmed" by calling the number on the fake invoice | The warning says to call a number you already have | The bot cannot see whether anyone called |
| A scan or photo is misread | It always goes to Review, with a note to compare the numbers | A person can still accept it without comparing |
| A genuine-looking invoice from an invented supplier | It is marked as a new supplier | It cannot prove that an invoice is genuine |

## Next steps

1. **Test many more scans and photos**, to learn how often Claude misreads them. The result shows whether every scan really needs a person.
2. **Record why a warning was accepted**: real problem or false alarm. This is the only way to improve the rules with evidence.
3. **Export for one accounting program**, chosen after asking the first users what they use.
4. **Second person for a changed bank account**, so one hurried click is not enough.
