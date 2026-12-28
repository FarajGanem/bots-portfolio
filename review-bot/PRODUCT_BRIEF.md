# Code review bot: product brief

Reviews pull requests on GitHub and comments on the exact line, only when it can show what goes wrong.

- **Stage:** Working prototype. The fixed rules have run live on GitHub. The Claude part has been measured on test changes, but not on a real pull request.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

Small mistakes pass code review because reviewers are busy. Review bots exist, but developers mostly ignore them. A [study of 16 AI review actions](https://arxiv.org/html/2508.18771v2) with more than 22,000 comments found that between 0.9% and 19.2% of a tool's comments led to a change. For human reviewers it was about 60%.

So the shortage is not comments. It is comments worth reading. **The product competes for attention, and each wrong comment makes the next correct one less likely to be read.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Author of the change | Real mistakes, early, with a fix that can be applied | They read a bot's comments if there are few and they are right |
| Human reviewer | Small mistakes out of the way, so they can judge the design | They do not start to rely on the bot and look less closely |
| Team lead | Control over cost, and over what the bot may do | Sending code to an outside API is allowed |

It fits small teams on GitHub. It does not fit projects that live from outside contributions, because pull requests from forks cannot be reviewed.

## Scope

**Included:** comments on lines, suggested fixes, use in GitHub Actions or on a developer's computer, and fixed rules that need no AI.

**Left out on purpose:**

- **Approving a change.** An approval means responsibility, which a bot cannot take.
- **Style and naming.** Linters do this better and for free.
- **Running the code.** The bot reads code from strangers, and running it would open a security hole.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| A finding needs the line and a situation that goes wrong | "This might be a problem" is the kind of comment people learn to skip | Vague but correct suspicions are lost |
| A second request tries to disprove each finding | The first one is asked to find problems, so it tends to find them | More time and a second paid request, and some real findings are dropped |
| At most 10 comments, most serious first | Attention is the scarce resource | Smaller problems are only counted |
| No approval, and no blocking unless the team turns it on | One wrong block costs more goodwill than ten good comments earn | A serious finding can be ignored |
| It starts with a label | The team decides which changes are worth the cost | People can forget the label |

## Success metrics

**Main metric:** share of comments that lead to a change in the code. The proposed target is 40%, about twice the best tool in the study and still below human reviewers.

**Limit that must hold:** fewer than one wrong comment per ten pull requests. This too is a proposal, to be adjusted with the first team.

### Before launch

Measured with `review-bot eval` on [13 small changes](sample-data/held_out.toml). The targets are proposals.

| Metric | Target | Fixed rules | With Claude |
|---|---|---|---|
| Known problems found | at least 7 of 9 | 4 of 9 | 9 of 9 |
| Clean changes left alone | 4 of 4 | 4 of 4 | 4 of 4 |
| Wrong comments | 0 | 0 | 0 |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

The order of these goals is deliberate: a missed problem leaves the team where it was, while a wrong comment makes things worse. The test changes are short, and real pull requests are not. Four clean changes are also too few to promise a low rate of wrong comments.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Findings per review, and how many are serious | Yes, in the log of reviews |
| Comments that led to a change | **No. The bot does not check what happened to its comments** |
| Findings rejected by the second look | Counted during a review, but not stored |

## Launch plan

1. **Old pull requests.** Run it with `--dry-run` on changes that are already merged, and judge each comment by hand.
2. **Volunteers.** One repository, with the label only. Ask the authors which comments were worth it.
3. **All pull requests** in that repository, if at least 40% of the comments led to a change. Otherwise tighten the rules first.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| Reviewers rely on it and look less closely | "No problems found" always says that this is not an approval | Whether people notice |
| Text in a change gives instructions to the model | The bot has no way to approve or run anything, and its text is cleaned before posting | A hidden instruction could still make it miss something |
| Secrets in the code reach the API | Known formats are hidden before sending | Unknown formats are not |

## Next steps

1. **Run it with Claude on real, already merged pull requests.** All targets are met on the test changes, so these are now too easy to show where the bot fails.
2. **Record whether each commented line was changed later.** It is the main metric, and GitHub already has the data.
3. **Learn from dismissed comments**, by listing which rules are ignored most often.
4. **Read files that call the changed code**, since broken callers in other files go unnoticed today.
