# OSINT desk: product brief

Turns a research question into an intelligence report in which every claim can be checked.

- **Stage:** Working prototype. Collection was tried on real sources. The assessment was tried with simulated answers only.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

Collecting open sources is slow, and most of the time goes to opening, copying and sorting. General AI assistants are fast, but a reader cannot easily tell a sourced claim from an invented one, or five independent reports from five copies of one. Existing open-source platforms such as [Taranis AI](https://github.com/taranis-ai/taranis-ai) serve teams that monitor many sources all day. They are heavy for one person with one question.

**The product is not the summary. It is a report whose weak points are visible.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Threat intelligence or security analyst | A sourced first draft in minutes | Checking the draft is faster than collecting by hand |
| Product or risk manager | An answer they can act on, and how sure it is | They read the confidence level, not only the summary |
| Researcher or journalist | The evidence, kept as it was on that day | They need the original text later |

## Scope

**Included:** news feeds, web search, single pages, public Telegram channels, groups the user already belongs to, reports in English and Hebrew.

**Left out on purpose:**

- **Research on private people.** The harm is large, and the user's reason cannot be verified.
- **Joining groups or using cover accounts.** It deceives people and breaks platform rules.
- **Getting around blocks, logins and paywalls.** The report names the gap instead.
- **Continuous monitoring.** One good answer comes first.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| No checked quote, no finding | An invented source destroys trust in the whole report | A real finding is lost when it is quoted inexactly. The report says how many were left out |
| Rules can lower confidence but never raise it | Models tend to sound sure | Some solid findings from a single good source look weaker than they are |
| Unknown sources are rated F | Guessing a rating would hide a judgement that belongs to the analyst | Someone has to maintain the ratings |
| A second request tries to disprove each finding | The writer of a claim is a poor judge of it | More cost and time per report |
| Collected text is saved | Pages change and disappear | Copies need care with copyright and personal data |

## Success metrics

**Main metric:** minutes from question to a report that the analyst is willing to send, including checking.

**Limit that must hold:** no finding cites a source that does not contain the quote.

### Before launch

The targets are proposals.

| Metric | Target | Result |
|---|---|---|
| Findings that a person confirms from their quotes | at least 9 of 10 | Not measured yet |
| Findings rated too confidently, in a person's view | at most 1 of 10 | Not measured yet |
| Important events missed, compared with a manual search | at most 2 of 10 | Not measured yet |
| Cost of one report | under $1 | Not measured yet |

### After launch

| Metric | Can it be measured today? |
|---|---|
| Statements left out because the evidence did not hold up | Yes, the number is in every report |
| Sources that could not be read | Yes, listed in every report |
| Findings that the analyst changed | No, and this is the most important gap |

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| A real quote is misunderstood | A second check, and the quote next to the claim | Whether people read the quotes |
| Collected text tries to give the model orders | The model has no tools while it reads, and its quotes are checked | A manipulated source can still colour the wording |
| Several sources repeat one false claim | Copies count once, and Claude looks for a shared origin | Coordinated campaigns that reword the claim |
| Misuse against individuals | Tasks about private people are declined, contact details are removed | Offline mode cannot judge a task |
| Platform terms, above all Telegram's | Public previews by default, account access only after sign-in | The user has to check their own case |

## Next steps

1. **Measure the assessment** on ten questions with answers known to a person.
2. **Let the analyst mark findings** as right or wrong, to learn from corrections.
3. **Compare two reports on one subject**, to show what changed.
4. **Suggest Telegram channels** that trusted sources often link to.
