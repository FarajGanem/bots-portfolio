# Booking bot

Customers write "a haircut on Friday after 2?" and get buttons with free times. The bot books, moves and cancels appointments, sends reminders and tells the owner what changed.

![A customer asks for a haircut, picks a time and confirms it, then moves the appointment and gets a reminder. The owner sees each change](demo.gif)

*A replay of real output from the offline mode. Fern & Fold Hair Studio and its customers are fictional.*

## The problem

A small business loses bookings when nobody can answer the phone, and loses time when every appointment takes five messages back and forth. A chatbot that only talks does not help, and one that writes to the calendar on its own will sooner or later book the wrong thing.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Customer<br>message] --> B[Claude decides<br>what to look for]
    B -- tool call --> C[Code finds<br>free times]
    C --> D[Buttons with<br>free times]
    D --> E{Customer<br>confirms?}
    E -- yes --> F[Code checks again<br>and books]
    E -- no --> A
    F --> G[Calendar, owner<br>and reminders]
```

- **Claude acts through tools, within limits.** It can search for times and prepare a booking. It has [no tool that books](src/booking_bot/engines.py). Only the customer's own yes does that.
- **The summary is written by code.** What the customer confirms is exactly what gets booked, whatever Claude wrote. A reply with a clock time that no tool or setting gave is replaced.
- **No double bookings.** The time is checked again at the moment of booking, in one database step. In a test, 12 connections tried to book the same slot at once and one succeeded.
- **Calendar maths is ordinary code.** Opening hours, breaks, closed days, notice periods and clock changes are in [`slots.py`](src/booking_bot/slots.py).
- **Google Calendar is optional.** Events that people add block those times. If the calendar cannot be read, the bot offers nothing and calls a person.
- **Mistakes are cheap.** Double taps, old buttons and restarts do no harm, and a failed move keeps the old appointment.

## Try it in two minutes

You need Python 3.11 or later. No API key is needed for the offline mode.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/booking-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
booking-bot --offline chat
```

Try "a haircut next week", press a time by typing its number, then "move my appointment to Saturday" and "cancel my appointment".

The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) explains how to run it on Telegram and connect Google Calendar.

## Test results

Offline mode reads English word patterns. These are its results on [20 labelled messages](sample-data/eval/held_out.jsonl) that were written to be difficult and not used to write the patterns:

| Correct | Offline mode | With Claude |
|---|---|---|
| What the customer wants (book, move, cancel, a person, or a chat reply) | 15 of 20 | **19 of 20** |
| Service | 10 of 13 | 12 of 13 |
| Days | 8 of 13 | 9 of 13 |
| Hours | 9 of 13 | 11 of 13 |
| Everything right | 12 of 20 | **15 of 20** |

The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. In one of its five misses it answered "in two weeks, any day except Monday" without searching. In the other four it searched a wider or narrower range than the label, for example the whole afternoon and evening for "Friday afternoon", or without Sunday for "the week of 16 November".

In offline mode, two things changed after the first run, which had 10 of 20 right: "afternoon" was misread because of a bug, and words such as "burning" now go straight to a person. Its remaining mistakes are sentences like "before my sister's wedding on the 14th". Most of them end with a person or a wrong list of times. None can end in a wrong booking without the customer confirming it.

**What has been tested, and what has not.** 107 automated tests cover the calendar rules, double bookings, moves, reminders and restarts. Telegram and Google Calendar run over real HTTP against small local copies of their APIs. Claude's tool calls run through the official SDK with simulated responses. The messages above ran with the live model. The bot has not yet been run with a real Telegram account or a real Google Calendar.

```bash
pip install -e ".[dev]"
pytest
booking-bot --offline eval
```

## Project layout

| Path | What it does |
|---|---|
| `src/booking_bot/engines.py` | Claude with tools, and the offline patterns |
| `src/booking_bot/desk.py` | What a chat may do, confirmations and reminders |
| `src/booking_bot/slots.py`, `when.py` | Free times, and reading phrases such as "next Friday" |
| `src/booking_bot/store.py` | Appointments and chat state in SQLite |
| `src/booking_bot/google.py`, `telegram_app.py` | Google Calendar and Telegram |
| `sample-data/` | Fictional studio and labelled messages |
| `bot.toml` | Describes the bot to the control center in this repository |
