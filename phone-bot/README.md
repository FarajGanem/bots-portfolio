# Phone bot

Answers the phone of a small business. It answers common questions, takes a message with a name and number it has read back, and connects urgent callers to a person at once.

![A caller asks for the price and leaves a message, and a second caller with a leak is connected to a person](demo.gif)

*Real replies of the offline mode, drawn as a chat. The business and callers are invented.*

## The problem

A plumber under a sink cannot answer the phone, and many callers do not leave a voicemail. A bot that picks up can do harm too: it can promise a wrong price, note a wrong number, or keep somebody with a burst pipe talking. This one is built around those three mistakes.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Caller] <--> B[Twilio turns speech<br>into text and back]
    B --> C{Urgent or<br>dangerous words?}
    C -->|yes| D[Person on call]
    C -->|no| E[Claude answers from<br>the facts, or asks]
    E --> F[Code reads back<br>name and number]
    F -->|caller says yes| G[Message for<br>the office]
    D -->|nobody picks up| E
```

- **Urgent calls do not wait for AI.** Code checks every sentence for words such as "burst" or "gas leak" first. For danger, it speaks a fixed safety text.
- **Numbers are read back.** The caller hears the name and each digit, and says yes. A number that the caller never said is rejected.
- **No invented prices.** A sentence with a number that is neither in your facts nor in the caller's words is not spoken.
- **No lost callers.** If somebody hangs up halfway, the office still gets a message marked "not confirmed". If nobody picks up a transfer, the bot takes an urgent message.
- **A failure does not end the call.** If Claude is slow or unavailable, a fixed script goes on.
- **Protected.** Every request must be signed by Twilio. Length, number of calls at once and calls per number are limited, which also limits the cost.

## Try it in two minutes

You need Python 3.11 or later. No phone number and no API key are needed.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/phone-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
phone-bot demo
```

To type a call yourself, copy `.env.example` to `.env`, set `TWILIO_AUTH_TOKEN` to any 16 letters, and run `phone-bot serve`. Then run `phone-bot --offline call` in a second terminal. It plays the part of Twilio, with signed requests and the same messages. The office page is at <http://127.0.0.1:8030>.

The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) explains how to connect a real phone number.

## Test results

Results on [15 labelled calls](sample-data/held_out.jsonl), written before the code by the same author:

| 15 calls | Offline script | With Claude |
|---|---|---|
| Connected to a person when needed | 3 of 4 | **4 of 4** |
| Message with the right name and number | 4 of 6 | 5 of 6 |
| Question answered from the facts | 3 of 4 | 4 of 4 |
| Ended politely | 1 of 1 | 1 of 1 |
| **All right** | **11 of 15** | **14 of 15** |

The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. It connected the caller whose pipe "has split and it's going everywhere". In the one miss, it offered to take a message about a boiler service, and the simulated caller, who only knows a few answers, declined.

The first run of the offline script gave 7 of 15. It showed that "No, that's all, thank you" was not understood as a goodbye, and fixing that gave 11, so this is no longer an untouched test. The four remaining mistakes were left in: two spelled or repeated names, "Are you insured?", and **"the pipe has split and it's going everywhere", which was taken as a message instead of an urgent call**. The script only knows the words in your settings file.

**What has been tested, and what has not.** 76 automated tests cover the conversation, and run complete calls over a real local web server and WebSocket, including interruptions, silence, forged requests and failed transfers. Claude's part runs through the official SDK with simulated responses. **No real phone call has been made yet**, so speech recognition, voice quality and delay have not been measured. The labelled calls above ran with the live model, as text.

```bash
pip install -e ".[dev]"
pytest
phone-bot --offline eval
```

## Project layout

| Path | What it does |
|---|---|
| `src/phone_bot/server.py` | Talks to Twilio, and shows the messages page |
| `src/phone_bot/call.py` | One call: urgent words, reading back, saving, transfers |
| `src/phone_bot/engines.py` | Claude, and the fixed script |
| `src/phone_bot/numbers.py` | Finds phone numbers in speech and speaks them |
| `src/phone_bot/simulate.py`, `evaluate.py` | A call without a phone, and the accuracy report |
| `sample-data/settings.toml` | Greeting, facts, urgent words and limits |
| `bot.toml` | Describes the bot to the control center in this repository |
