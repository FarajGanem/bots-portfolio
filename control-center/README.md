# Control center

Runs all the bots in this repository from one page. It shows what needs a person, starts and stops each bot, and limits what they spend on the Claude API.

![The overview lists the bots and the items waiting for a person. Claude turns an uploaded meeting transcript into a task list, an invoice is accepted with one click, and the budget page is opened](demo.gif)

*The real pages, with Claude Opus 5.6 connected through OpenRouter. All companies, people and documents are invented.*

## The problem

One bot is easy to look after. With five, each has its own commands, settings, log and API key. Nobody notices when one stops at night, items that need a decision wait in different places, and the bill for all of them arrives as one number.

## How it works

```mermaid
flowchart LR
    P[A person<br>in the browser] --> C[Control center]
    C -- starts, stops,<br>runs tasks --> B[Bots, each in<br>its own environment]
    B -- status and items<br>that need a person --> C
    B -- requests with a<br>stand-in key --> G[Gateway inside the<br>control center]
    G -- real key,<br>within budget --> A[Claude API]
```

- **One list of decisions.** Tickets, hot leads, doubtful invoices and unclear tasks from all bots appear together. Many can be handled right there. Risky ones, such as a changed bank account, have no one-click approval.
- **Bots that stay up.** A service that crashes is restarted with growing pauses. After five failures in a row it is given up, with the last message on the overview. Services resume when the control center starts again.
- **A budget that is enforced.** Bots reach Claude through a local gateway. It counts the cost of each request, per bot and model, and refuses new ones when a monthly budget is used up. The bots then continue in offline mode.
- **One key, in one place.** Bots get a stand-in key that works only on this computer. The real one never reaches them, and secrets are hidden in logs and results.
- **Any bot can join.** A [`bot.toml` file and a status command](CONNECTING.md) are enough. The bots share no code with the control center and still work without it.

## Try it

You need Python 3.11 or later. No API key is needed.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/control-center
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
control-center setup     # installs every bot in its own environment, takes a few minutes
control-center demo      # loads sample data and starts
```

Open http://127.0.0.1:8700. The demo keeps its data in a separate `demo-data` folder and never calls Claude. For real use, run `control-center start`.

The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) covers daily use and limits.

## Security

The control center can start programs, so it answers only to this computer. It listens on `127.0.0.1`, refuses other host names (DNS rebinding) and refuses forms sent by other websites. There is no sign-in: anyone who can use your account on this computer can use it.

Bots are ordinary programs that run with your permissions. The gateway keeps the key away from their code and logs, but it is not a sandbox. Connect only bots you trust.

## Test results

| What was tested | How |
|---|---|
| Starting, stopping, crashes, restarts and leftovers of a crash | Automated tests with real processes |
| Cost, budgets, streaming and errors | The official Claude SDK over real HTTP, with an imitation of the Claude API behind the gateway |
| The support, invoice, lead and meeting bots through the gateway | One request each, with the same imitation. With the budget set to zero, the support bot went on in offline mode |
| The gateway with a live model | The support, invoice, lead and meeting bots ran their sample data with Claude Opus 5.6 through OpenRouter. The estimated cost was $0.48 |
| The pages | Clicked through in Chromium on Linux, on a desktop and a phone-sized window |

The browser test found a mistake that the automated tests had missed: a privacy header made browsers send forms in a way the control center itself refused, so no button worked. It is fixed, and there is a test for it now.

**What has not been tested.** The gateway with a key from Anthropic instead of OpenRouter, a live Telegram connection, and running on Windows or macOS. Costs are estimates from [published prices](src/control_center/prices.py), not your invoice.

```bash
pip install -e ".[dev]"
pytest
```

## Project layout

| Path | What it does |
|---|---|
| `src/control_center/manifest.py` | Reads and checks `bot.toml` |
| `src/control_center/center.py` | Settings, services, tasks, status and budgets |
| `src/control_center/process.py` | Keeps services alive and stops whole process trees |
| `src/control_center/gateway.py`, `prices.py` | Gateway to the Claude API and its cost |
| `src/control_center/web.py`, `templates/`, `static/` | The pages |
| `src/control_center/store.py` | Runs, events and usage in SQLite, settings in a private file |
| `CONNECTING.md` | How to connect another bot |
