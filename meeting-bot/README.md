# Meeting bot

Turns a meeting transcript into minutes and a task list. Every task has an owner, a due date and the sentence it came from, so anyone can check it in seconds.

![Sentences in a transcript are highlighted one by one, and each becomes a task or decision in the minutes](demo.gif)

*Drawn from the bot's real offline output for one sample meeting. The bot itself writes files and has no window. All people and meetings are invented.*

## The problem

People leave a meeting with different ideas of who promised what. Automatic summaries help, but they sometimes invent a task, give it to the wrong person or turn "maybe" into a deadline. This bot shows its evidence and marks what is uncertain.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Transcript from Teams,<br>Zoom or a text file] --> B[Claude finds tasks,<br>decisions and questions]
    B --> C{Quote found in<br>the transcript?}
    C -- no --> D[Left out,<br>and counted]
    C -- yes --> E[Code matches the owner<br>and calculates the date]
    E --> F[Minutes, task list<br>and calendar file]
```

- **No quote, no task.** Claude must copy the sentence behind each item. If the transcript does not contain it, the item is left out and the minutes say how many were.
- **Dates are calculated, not guessed.** Claude returns the words, such as "by next Friday". [Code](src/meeting_bot/dates.py) turns them into a date based on the day of the meeting.
- **Doubts are visible.** Tasks without an owner, without a clear date or with an "if" are listed under "Check these".
- **Fits what you already use.** You get Markdown minutes, a CSV file for Excel or a task tool, and a calendar file with the due dates.

## Try it in two minutes

You need Python 3.11 or later. No keys are needed for the offline mode.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/meeting-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
meeting-bot --offline write sample-data/meetings/2026-12-01-launch-planning.vtt
```

The files are in the `output` folder. To use Claude, copy `.env.example` to `.env`, add your `ANTHROPIC_API_KEY` and leave out `--offline`. See the [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)).

## Test results

Offline mode looks for sentences such as "I'll send it by Friday". Real conversations are rarely that tidy, and the numbers show it:

| Meetings | Tasks found | Right owner | Right date | False tasks |
|---|---|---|---|---|
| 3 tidy meetings, offline mode, which was written for them | 12 of 12 | 12 | 12 | 0 |
| The same 3 meetings, with Claude | 12 of 12 | 12 | 12 | 0 |
| 2 meetings with natural speech, offline mode | 2 of 10 | 2 | 2 | 2 |
| The same 2 meetings, with Claude | **10 of 10** | 10 | 9 | 0 |

The rows with Claude are one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. For one task it found no due date where a person had listed one.

In the meetings with natural speech people say things like "That's on me. Give me until the fifteenth." Understanding that is what Claude is for. Use offline mode to try the program, not for real minutes.

**What has been tested, and what has not.** The automated tests cover transcript formats, date calculation, quote checks, all three output files and API errors. The Claude side runs through the official SDK with simulated responses. The meetings above ran with the live model. Transcripts of real meetings have not been tried.

```bash
pip install -e ".[dev]"
pytest
meeting-bot --offline eval sample-data/held-out
```

## Project layout

| Path | What it does |
|---|---|
| `src/meeting_bot/transcript.py` | Reads Teams, Zoom, SRT and text transcripts |
| `src/meeting_bot/engines.py` | Claude engine with quote checks, and the offline engine |
| `src/meeting_bot/dates.py` | Turns spoken deadlines into dates |
| `src/meeting_bot/output.py` | Markdown, CSV and calendar files |
| `src/meeting_bot/evaluate.py` | Accuracy report |
| `src/meeting_bot/status.py`, `bot.toml` | Connection to the [control center](../control-center/) |
| `sample-data/` | Invented meetings with the tasks a person would list |
