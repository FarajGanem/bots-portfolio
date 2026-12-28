# Code review bot

Reviews a pull request on GitHub and comments on the exact line, with the situation that goes wrong and a fix when there is one. It never approves, never blocks and never runs the code it reads.

![A change to a shop program gets four comments, each under the line that causes the problem](demo.gif)

*Real findings of the fixed rules, drawn on an invented change.*

## The problem

Small mistakes slip through review because people are busy, and most review bots make that worse: a [study of AI review actions](https://arxiv.org/html/2508.18771v2) found that at most 19% of their comments led to a change in the code. The same study found that short comments on a specific place, with code, are acted on most. This bot is built around that, and prefers silence to a guess.

The [product brief](PRODUCT_BRIEF.md) explains who it is for, what was decided and why, and how success is measured.

## How it works

```mermaid
flowchart LR
    A[Pull request<br>with a label] --> B[Fixed rules]
    A --> C[Claude looks<br>for problems]
    C --> D[Code checks that<br>the line exists]
    D --> E[Claude tries to<br>disprove each one]
    B --> F[Most serious<br>first, at most 10]
    E --> F
    F --> G[One review with<br>comments and fixes]
```

- **Every finding needs evidence.** Claude must quote the line and name an input that goes wrong. Code drops a finding whose line is not part of the change.
- **A second look.** A separate request tries to disprove each finding. Only confirmed ones are posted.
- **Fixed rules for known mistakes.** Secrets, SQL built from text, hidden errors and [others](src/review_bot/rules.py). Python is read as a syntax tree, so the word `eval` in a sentence is not a finding.
- **Fixes that fit.** A suggested change is dropped if the Python file could no longer be read after applying it.
- **No repeats.** After a new commit, only new problems get a comment.
- **Safe with untrusted code.** The bot only reads text. Secrets are hidden before anything is sent to Claude, and Claude's text cannot ping people or add HTML. Instructions hidden in a change cannot make it approve, because it has no way to approve.

## Try it in two minutes

You need Python 3.11 or later. No API key is needed for the fixed rules.

```bash
git clone https://github.com/FarajGanem/bots-portfolio.git
cd bots-portfolio/review-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
review-bot --offline patch sample-data/change.patch
```

In a project of your own, `review-bot local --base main` reviews your changes before you push them.

The [user guide](USER_GUIDE.md) ([עברית](USER_GUIDE.he.md)) explains how to add it to your repository.

## Test results

Results on [13 small changes](sample-data/held_out.toml), written before the rules by the same author:

| 13 small changes | Fixed rules only | With Claude |
|---|---|---|
| Known problems found | 4 of 9 | **9 of 9** |
| Clean changes left alone | 4 of 4 | 4 of 4 |
| Wrong comments | 0 | 0 |

The Claude column is one run with Claude Opus 5.6 on 28 December 2026, through OpenRouter. These changes are a few lines each, so expect less on large pull requests.

The rules alone miss everything that needs understanding, such as a changed permission check or a payment that is charged twice. Claude found both. Run over all 82 Python files that were in this repository, the rules gave one comment. It points at a query built from fixed text inside the program, so it was not a real problem.

**What has been tested, and what has not.** 87 automated tests cover diffs made by real Git, all rules, repeated reviews, forged markers and refused comments. The bot also ran live on GitHub, with the fixed rules only: on [this demo pull request](https://github.com/FarajGanem/bots-portfolio/pull/8) it commented on all four planted problems. Claude's part runs through the official SDK with simulated responses. The changes above ran with the live model, but not yet on a real pull request.

```bash
pip install -e ".[dev]"
pytest
review-bot --offline eval
```

## Project layout

| Path | What it does |
|---|---|
| `action.yml` | Runs the bot in GitHub Actions |
| `src/review_bot/claude.py` | Finds problems with Claude, then tries to disprove them |
| `src/review_bot/rules.py` | Fixed rules, and hiding of secrets |
| `src/review_bot/findings.py` | Checks on lines, fixes and wording |
| `src/review_bot/github.py`, `diff.py` | Pull requests, and which lines can get a comment |
| `src/review_bot/review.py`, `evaluate.py` | One review from start to end, and the accuracy report |
| `bot.toml` | Describes the bot to the control center in this repository |
