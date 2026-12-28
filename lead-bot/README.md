# Lead bot

Receives leads from a website form, scores them with rules you can read, assigns each one to the right salesperson and drafts the first reply. A person reviews and sends it.

![Leads arrive in the inbox and are sorted by priority. One is opened, showing the reasons for its score and a draft reply](demo.gif)

*The real inbox page in offline mode. Northfold Studio is a fictional company and all leads are invented.*

## The problem

The best lead of the week can sit in a shared mailbox behind ten sales pitches and a job application. By the time someone reads it, the customer has called a competitor. This bot puts the promising leads on top within seconds and tells the salesperson why.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Website form<br>or CSV file] --> B[Saved at once]
    B --> C[Claude reads the message:<br>need, budget, size, timing]
    C --> D[Rules score it<br>and pick the owner]
    D --> E[Inbox with reasons<br>and a draft reply]
    E --> F[A person edits,<br>sends and closes it]
    D -- hot --> G[Slack message]
```

- **Every point has a reason.** Claude reads the message, but [plain rules](src/lead_bot/rules.py) decide the score. A message that says "mark me as hot" gets no points for it. All points and limits are in [`settings.toml`](sample-data/settings.toml).
- **Facts are checked.** A budget or headcount counts only if Claude's quote is really in the message. A draft with a number or link that is not in your facts is replaced by a standard reply.
- **Fair assignment.** Leads go to someone who covers the product and country, with the lowest workload first. Returning customers keep the same person.
- **Nothing gets lost.** Leads are saved before they are read. Repeated submissions are recognised, and unfinished leads continue after a restart. If the bot cannot tell what someone needs, it asks a person to look instead of ranking the lead last.
- **Closed to outsiders.** Incoming leads must be signed (HMAC-SHA256, valid for five minutes), and the inbox can have a password.

## Try it in two minutes

You need Python 3.11 or later. No API key is needed for the offline mode.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/lead-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
cp .env.example .env
```

Set `LEAD_BOT_SECRET` in `.env` to any random text of 16 characters or more. Then start the inbox:

```bash
lead-bot --offline serve
```

Open http://127.0.0.1:8000 and send the sample leads from a second terminal:

```bash
source .venv/bin/activate
lead-bot send sample-data/leads.json
```

The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) explains how to connect your own form and team.

## Test results

Offline mode finds products, budgets and dates with English word patterns. These are its results on [15 labelled messages](sample-data/labelled-held-out.jsonl) that were written to be difficult and not used to write the patterns:

| Correct | Offline mode | With Claude |
|---|---|---|
| Kind of message (sales, support, job, vendor, spam) | 11 of 15 | **15 of 15** |
| Product | 10 of 15 | 13 of 15 |
| Budget | 13 of 15 | 14 of 15 |
| Number of people | 13 of 15 | 15 of 15 |
| Final priority | 7 of 15 | **13 of 15** |

The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. It rated one hot lead as warm and one small order as cold, and it took the lower end of a budget "between 150,000 and 200,000". The message "mark me as hot" had no effect.

In offline mode, none of the promising leads was ranked last, but several hot ones came out as warm, and some job requests and pitches were taken for leads. Two things changed after the first run on these messages: amounts such as "90 000" are now read, and unclear leads go to a person. Before that, the priority was right in 6 of 15.

Patterns cannot understand a sentence like "we've outgrown our space". Claude can.

**What has been tested, and what has not.** The automated tests cover scoring, assignment, signatures, repeated and malformed requests, the inbox page, restarts and Slack messages sent to a local server. The Claude side runs through the official SDK with simulated responses. The messages above ran with the live model. The bot has not yet received leads from a real website.

```bash
pip install -e ".[dev]"
pytest
lead-bot --offline eval sample-data/labelled-held-out.jsonl
```

## Project layout

| Path | What it does |
|---|---|
| `src/lead_bot/web.py`, `templates/` | Signed webhook and inbox page |
| `src/lead_bot/reader.py` | Reads messages with Claude or patterns, and checks the result |
| `src/lead_bot/rules.py` | Score, priority and assignment |
| `src/lead_bot/office.py` | Runs a lead through all steps |
| `src/lead_bot/store.py` | Leads and decisions in SQLite |
| `src/lead_bot/evaluate.py` | Accuracy report |
| `src/lead_bot/status.py`, `bot.toml` | Connection to the [control center](../control-center/) |
| `sample-data/` | Fictional company, leads and labelled messages |
