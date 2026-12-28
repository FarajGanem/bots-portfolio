# OSINT desk

Give it a question in plain words. It searches news sites, web pages and Telegram, and writes an intelligence report in which every claim carries a quote that code has checked.

![A collection report on exploited vulnerabilities, with passages quoted from CISA, BleepingComputer and a Telegram channel](examples/collection-report.png)

*A real run on 28 December 2026 without an AI key, so it lists passages and gives no assessment. [Read the whole report](examples/collection-report.md).*

## The problem

An analyst spends hours opening tabs, copying links and noticing that five articles repeat the same press release. AI tools write the summary in seconds, but they can invent a source or sound certain without reason. This program does the collecting, keeps the evidence and shows how strong each claim really is.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Task in<br>plain words] --> B[Claude writes questions<br>and search words]
    B --> C[Code collects from feeds,<br>search, pages and Telegram]
    C --> D[Reposts are linked,<br>contact details removed]
    D --> E[Claude writes findings<br>with exact quotes]
    E --> F{Quote found in<br>the source?}
    F -- no --> G[Left out,<br>and counted]
    F -- yes --> H[Second check tries<br>to disprove it]
    H --> I[Code grades it and<br>writes the report]
```

- **No quote, no finding.** Code looks up every quote in the collected text. A finding whose quotes are not there is dropped, together with any summary line that rests on it.
- **Ten copies are one source.** Near-identical texts, forwarded Telegram messages and items from one publisher count once.
- **Code limits the confidence.** Claude proposes a level. [Rules](src/osint_desk/grading.py) can only lower it, for example to "low" when there is a single source of unknown quality.
- **Recognised standards.** Sources and information are graded with the [Admiralty code](https://en.wikipedia.org/wiki/Admiralty_code). Likelihood terms and the separation from confidence follow [ICD 203](https://archive.dni.gov/files/documents/ICD/ICD-203.pdf), the US analytic standard.
- **Gaps are part of the report.** It lists every source that could not be read, what is still unknown and which signs would change the assessment.
- **Limits by design.** It declines tasks about private people, removes email addresses and phone numbers, respects `robots.txt` and never joins a group.

## Try it in two minutes

You need Python 3.11 or later. No keys are needed to collect.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/osint-desk
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
osint-desk serve
```

Open http://127.0.0.1:8040, or work from the command line:

```bash
osint-desk report "Which software vulnerabilities were exploited this week?" --days 7 --channel thehackernews
```

For the assessment, copy `.env.example` to `.env` and add your [OpenRouter](https://openrouter.ai) key. Reports can be written in English or Hebrew. See the [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)).

## Test results

Collection was tried on real sources on 27 and 28 December 2026:

| Source | Result |
|---|---|
| Public Telegram channel | 123 messages from 14 days, read without an account |
| Telegram channel without a public preview | Reported as unreadable, as intended |
| Six news feeds | All six read. Full articles opened from CISA, BleepingComputer, CoinDesk and Cointelegraph |
| CoinDesk articles | Some refused with "too many requests". The feed summary was used instead |
| Hacker News search | Works, but often finds nothing for searches of three words or more |
| GDELT news search | Worked on the first day and did not answer on the second |

Real runs also exposed a mistake: a question about npm packages brought back an article about a military strike, because both contained "attacked". Offline mode now needs two matching words from the task.

**What has not been tested yet.** The assessment has only run with simulated answers, so nothing is claimed here about the quality of its findings. Reading groups through a personal Telegram account has been tested against a stand-in, not against Telegram.

```bash
pip install -e ".[dev]"
pytest
```

## Project layout

| Path | What it does |
|---|---|
| `sources.toml` | Feeds, Telegram channels and how far to trust each one |
| `src/osint_desk/collect/` | Feeds, search, pages, public channels and account groups |
| `src/osint_desk/net.py` | Careful downloads: public addresses only, `robots.txt`, pauses, size limits |
| `src/osint_desk/evidence.py` | Quote checks, repost detection, ranking and removal of contact details |
| `src/osint_desk/analyst.py` | Planning, assessment and the second check |
| `src/osint_desk/grading.py` | Rules for credibility and confidence |
| `src/osint_desk/llm.py` | OpenRouter client with a cost limit |
| `src/osint_desk/web.py` | The local page |
| `src/osint_desk/status.py`, `bot.toml` | Connection to the [control center](../control-center/) |
