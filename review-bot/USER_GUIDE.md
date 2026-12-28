# Code review bot: user guide

[עברית](USER_GUIDE.he.md)

## Add it to your repository

1. In your repository, open **Settings → Secrets and variables → Actions** and add `ANTHROPIC_API_KEY`. Without it only the fixed rules run. For an OpenRouter key, use the input `openrouter-api-key` instead of `anthropic-api-key`.
2. Create `.github/workflows/review.yml`:

```yaml
name: Review bot
on:
  pull_request:
    types: [labeled, synchronize]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    if: contains(github.event.pull_request.labels.*.name, 'ai-review')
    runs-on: ubuntu-latest
    steps:
      - uses: FarajGanem/bots-portfolio/review-bot@main
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

3. Create a label called `ai-review` and add it to a pull request. The review appears after the workflow finishes, and again after each new commit.

For a team, replace `@main` with a commit id, so the bot only changes when you decide.

| Option under `with` | Meaning | Default |
|---|---|---|
| `max-comments` | Most comments in one review | 10 |
| `fail-on` | Fail the check at `high`, `medium` or `low` | never |
| `model` | Claude model | `claude-opus-5-6` |

## Use it on your computer

Copy `.env.example` to `.env` and fill in what you need.

| Command | What it does |
|---|---|
| `review-bot local --base main` | Reviews your changes, also those not committed yet |
| `review-bot patch change.patch --output review.md` | Reviews a diff file and writes a report |
| `review-bot pr owner/name 12 --dry-run` | Shows the review of a pull request without posting it |
| `review-bot pr owner/name 12` | Posts the review |
| `review-bot watch --repos owner/name --label ai-review` | Keeps looking for pull requests to review |

The last three need `GITHUB_TOKEN`. Without `--label`, `watch` reviews every open pull request that is not a draft.

## Read a review

| Mark | Meaning |
|---|---|
| 🔴 high | Security, wrong or lost data, or a crash in normal use |
| 🟡 medium | Goes wrong in some situations |
| ⚪ low | A small but real defect |

If a comment has a suggested change, GitHub shows a button to apply it. Read it first: the bot has not run it.

"No problems found" is not an approval. It means that the bot saw nothing it could prove.

## What it can do

- Read any programming language when Claude is connected. The fixed rules cover Python, a little JavaScript, and secrets and merge conflicts in every file.
- Read the whole file around a change, up to 40,000 characters. Larger files are read around the changed parts.
- Split large pull requests over several requests.

## What it cannot do

- **Replace a reviewer.** It does not know why you make a change, and does not judge design.
- **See files that are not part of the change.** A broken caller in another file goes unnoticed.
- **Run code or tests.**
- **Comment on pull requests from forks.** GitHub gives those no secrets and a token that can only read. Do not switch the workflow to `pull_request_target` to get around that without knowing the risks.
- **Read binary files, generated files, or files so large that GitHub leaves out the diff.** The review names the ones it could not read.
- **Find every secret.** It knows common key formats and names such as `password`. Use GitHub's secret scanning as well.

In `patch` mode the file is not available, so the Python rules do not run.

## Privacy and cost

- With Claude connected, the changed files, title and description are sent to the Claude API. The default model, Claude Opus 5.6, requires Anthropic to keep data for 30 days. Check that this is allowed for your code.
- A review takes one paid request, and a second one if there is something to check. Large pull requests take more. A label keeps the cost in your hands.
- With `DATABASE_FILE` set, the bot keeps a log of reviews with counts and links, but no code.
