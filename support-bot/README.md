# Support bot

Answers customer questions on Telegram from a business's own documents, shows which section the answer came from, and passes the conversation to a person when the documents do not cover it.

![A customer gets two sourced answers, then a question the documents do not cover goes to the support team](demo.gif)

*Recorded from the bot's own output in offline mode. Harbor & Pine is a fictional shop, and all data here is invented.*

## The problem

Support teams answer the same questions about shipping, returns and opening hours every day. A general chatbot can take those over, but it may also invent a refund policy. This bot is built around the second risk: an answer that cannot be traced to a document never reaches the customer.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Customer message] --> B{Asks for a person,<br>or sensitive topic?}
    B -- yes --> H[Ticket in the<br>team's group]
    B -- no --> C[Claude reads the documents<br>and drafts a cited reply]
    C --> D{Quotes and numbers<br>found in the documents?}
    D -- yes --> E[Answer with source]
    D -- no --> H
    H --> F[Agent replies in the group,<br>customer gets it in the chat]
```

- **Checked in code, not only in the prompt.** Claude must return a quote for every section it uses. The bot looks the quote up in the document and checks that each number in the answer appears there too. If either check fails, a person takes over.
- **Rules come first.** Words such as "lawyer", "injured" or "speak to a human" open a ticket before any AI runs. You edit the list in [`business.toml`](sample-data/business.toml).
- **Real handoff.** The team answers by replying to the ticket in their Telegram group. The bot stays silent in that chat until someone sends `/close`.
- **Keeps working without the API.** If Claude cannot be reached, or no key is set, the bot searches the documents itself and quotes the best section word for word.

## Try it in two minutes

You need Python 3.11 or later. No keys are needed for the offline mode.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/support-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
support-bot --offline chat
```

To use Claude, copy `.env.example` to `.env`, add your `ANTHROPIC_API_KEY` and run `support-bot chat`. To connect Telegram and your own documents, follow the [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)).

## Test results

`support-bot eval` runs a file of questions with known answers. The 40 questions in [`held_out.jsonl`](sample-data/eval/held_out.jsonl) were not used to tune the search.

| 40 held-out questions | Offline mode | With Claude |
|---|---|---|
| Needs a person, and was handed off | 12 of 12 | 11 of 12 |
| Covered by the documents, answered from the right section | 9 of 28 | **27 of 28** |
| Covered by the documents, handed off anyway | 18 of 28 | 1 of 28 |
| Covered by the documents, answered from the wrong section | 1 of 28 | 0 of 28 |

The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. Its two misses did no harm: it asked back when the message was "asdf qwer zxcv" instead of calling a person, and it passed on "My package never showed up", which the documents do cover.

Offline mode is a cautious fallback. It matches words, not meaning, so "Will someone put the bed together for me?" does not find the section called "Assembly". Claude does.

**What has been tested, and what has not.** The automated tests run the Telegram side over real HTTP against a local stand-in for Telegram's API, and the Claude side through the official SDK with simulated responses. They cover the full handoff, rejected quotes and numbers, refusals, API errors and parallel customers. The questions above ran with the live model. The bot has not yet served real customers.

```bash
pip install -e ".[dev]"
pytest
support-bot --offline eval
```

## Project layout

| Path | What it does |
|---|---|
| `src/support_bot/knowledge.py` | Splits Markdown into sections and searches them (BM25) |
| `src/support_bot/engines.py` | Claude engine, offline engine and the answer checks |
| `src/support_bot/desk.py` | Decides who answers: rules, bot or person |
| `src/support_bot/telegram_app.py` | Telegram chat, team group and ticket replies |
| `src/support_bot/store.py` | Conversations and tickets in SQLite |
| `src/support_bot/evaluate.py` | Accuracy report |
| `src/support_bot/status.py`, `bot.toml` | Connection to the [control center](../control-center/) |
| `sample-data/` | Fictional documents, settings and test questions |
