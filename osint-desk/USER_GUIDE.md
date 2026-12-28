# OSINT desk: user guide

[עברית](USER_GUIDE.he.md)

## Set it up

1. Create a key at [OpenRouter](https://openrouter.ai/settings/keys) and give it a spending limit there.
2. Copy `.env.example` to `.env` and add the key as `OPENROUTER_API_KEY`.
3. Open `sources.toml` and keep the feeds you want. Add Telegram channels you trust.

Without a key the program still collects, but the report is a list of matching passages.

## Write a report

Run `osint-desk serve` and open http://127.0.0.1:8040. Type the task, choose how far to look back, and press Start. A report usually takes a few minutes, mostly because the program pauses between requests to the same site.

The same from the command line:

```bash
osint-desk report "How are ransomware groups getting into hospitals in Europe?" --days 60 --pdf
```

| Option | Use it to |
|---|---|
| `--days 60` | Look back up to 365 days. The default is 30 |
| `--language he` | Write the report in Hebrew |
| `--keywords "ransomware,NHS"` | Add words that a relevant text would contain |
| `--url https://...` | Include a page. Can be repeated |
| `--channel name` | Read a public Telegram channel. Can be repeated |
| `--group "Exact title"` | Read a group your account belongs to. Can be repeated |
| `--no-feeds`, `--no-search` | Use only the sources you name |
| `--pdf` | Also make a PDF, if Chrome, Chromium or Edge is installed |

### Tasks that work well

- Name the subject and the kind of answer: "Which attacks hit package registries this month, and how did they work?"
- Ask about events, organisations, products or threats.
- Avoid "Tell me everything about ...". Broad questions give shallow reports.

## What you get

Each report has its own folder under `output`:

| File | Use it for |
|---|---|
| `report.html` | Reading and printing |
| `report.md` | Pasting into a document |
| `sources.csv` | The source list in Excel, with a fingerprint of each text |
| `evidence.json` | Every text as it was collected, in case a page changes later |

`evidence.json` contains whole articles. Keep it for yourself and share the report.

## Read the grades

| Mark | Meaning |
|---|---|
| A to F | How reliable the best source behind the finding is. You decide this in `sources.toml`. Unknown sources get F |
| 1, 2, 3, 4, 6 | How credible the information is: confirmed by independent sources, probably true, possibly true, doubtful because sources disagree, cannot be judged |
| Confidence | How good the evidence is. High needs three independent sources, one of them rated A or B, and no evidence against it |
| Likelihood | How probable a judgement is, from "almost no chance" (1-5%) to "almost certain" (95-99%) |

"Likely" with low confidence means that it looks probable, but the evidence is thin.

**Before you use a report:** open the quotes behind the key points, read "What could not be read", and check the ratings of the sources that matter most.

## Telegram

**Public channels** need no account. The program reads the preview page that Telegram shows to everyone, up to about 200 messages back. Add channels with `--channel` or in `sources.toml`:

```toml
[[channels]]
name = "thehackernews"
reliability = "C"
```

**Groups**, and channels without a preview, can only be read through an account that already belongs to them:

1. Run `pip install -e ".[groups]"`.
2. Create an app at [my.telegram.org](https://my.telegram.org) and add `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` to `.env`.
3. Run `osint-desk telegram-login` and enter the code that Telegram sends you.
4. List the groups in `sources.toml` or with `--group`.

The program reads only the groups you list. It does not join groups, send messages, mark anything as read or collect member lists, and it replaces @names in messages with [user].

- The file in `telegram-session` gives full access to your account. Never share it. You can end the session in Telegram under Settings, Devices.
- Automated use can get an account limited or blocked. Consider a separate account for this work.
- Telegram's [content terms](https://telegram.org/tos/content-licensing) restrict automated collection and forbid using its data to train AI models. This program trains nothing, but the messages are sent to an AI model for analysis. Check that your use is allowed, and tell the group if you should.

## What it cannot do

- **Find Telegram channels for you.** You choose them.
- **Read pages behind a login or paywall, pages built entirely by scripts, PDF files, images or video.**
- **Get past a block.** If a site refuses or `robots.txt` says no, the report says so and moves on.
- **Know that a source is lying.** Two independent sources can be wrong together.
- **Always notice a shared origin.** Copied text is found by code. Reworded copies depend on Claude noticing them.
- **Follow a subject over time.** Each report is a single run.
- **Research private people.** Such tasks are declined when a key is set. Offline mode cannot judge a task, so this is your responsibility.

A quote proves that the source said it. It does not prove that it is true.

## Privacy, law and cost

- With a key, the task and up to 40 collected texts go to OpenRouter and the provider of the model. Do not include secrets in a task.
- Research leaves traces: the sites you read see your internet address.
- Follow the law and the terms of the sites you use. Laws on personal data also apply to public information.
- A report makes four model requests. `OSINT_MAX_COST` stops new requests once a report has cost that much. The request that crosses the limit is still paid for, so set a limit at OpenRouter too.
- A cheaper model can be set with `OSINT_MODEL`. It must support structured outputs.

## Troubleshooting

| You see | Do this |
|---|---|
| `no public preview` | The name is wrong, or it is a group or closed channel. Use the account method |
| `robots.txt does not allow it` | Open the page yourself, or find the same information elsewhere |
| `OpenRouter rejected the key` | Create a new key and update `.env` |
| `the cost limit ... was reached` | Raise `OSINT_MAX_COST`, or shorten the period |
| `not signed in` | Run `osint-desk telegram-login` |
| "Nothing that fits the task was found" | Add `--keywords`, look further back or add sources |
