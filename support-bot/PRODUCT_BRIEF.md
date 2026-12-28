# Support bot: product brief

Answers customer questions on Telegram from the business's own documents, and hands over to a person when they do not cover the question.

- **Stage:** Working prototype. It has had no real customers yet.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

A small support team answers the same questions about delivery, returns and opening hours every day. A chatbot could take these over, but a wrong answer can cost more than a slow one. In [Moffatt v. Air Canada](https://decisions.civilresolutionbc.ca/crt/crtd/en/525448/1/document.do) (2024), a Canadian tribunal ordered the airline to compensate a customer because its website chatbot had misdescribed the refund rules.

The product question is therefore: **how many questions can a bot take over without ever stating something the business did not write?**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Customer | A correct answer now, or a person who already knows the question | Customers accept a bot if a person is easy to reach |
| Support agent | Fewer repeated questions, without cleaning up after a bot | The team already works in Telegram |
| Business owner | Certainty that the bot invents no promises | The rules are written down and up to date |

It fits a shop with a few dozen short, stable policies. It does not fit a business where most questions are about one specific order, because the bot cannot look orders up.

## Scope

**Included:** sourced answers, follow-up questions, handoff to a Telegram group, replies from the team in the same chat, and a simpler mode when Claude is unavailable.

**Left out on purpose:**

- **Order lookup and account changes.** They need access to personal data and shop systems. Whether people trust the answers has to be settled first.
- **Photos and voice messages.** The bot asks for text instead.
- **Calculated answers**, such as a personal return deadline. A number that is not in the documents cannot be checked.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| Code looks up every quote and number before an answer is sent | An instruction in a prompt is a request. A check in code is a rule | Some correct answers go to a person, for example those with a calculated date |
| Words such as "lawyer" or "injured" open a ticket before any AI runs | These cases are too serious to depend on a model's judgement | A fixed list has gaps, and it also catches harmless messages |
| Tickets arrive in the team's Telegram group | The team has no new tool to learn | No assignment, queue or reporting |
| The bot is silent while a ticket is open | Two voices in one chat confuse the customer | A ticket that nobody closes keeps the bot switched off for that customer |
| Up to about 100,000 characters of documents are sent in full, without a search step | Search can miss the right section, and then a good answer is impossible | A higher price per question, reduced by caching |

## Success metrics

**Main metric:** share of conversations solved without a person, where the customer does not come back with the same question within 24 hours. The second half matters, because a bot can raise the first number simply by being hard to escape.

**Limit that must hold:** no answers that contradict the documents.

### Before launch

Measured with `support-bot eval` on [40 test questions](sample-data/eval/held_out.jsonl). The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Needs a person, and was handed off | 12 of 12 | 12 of 12 | 11 of 12 |
| Covered by the documents, answered from the right section | at least 24 of 28 | 9 of 28 | 27 of 28 |
| Answered from the wrong section | 0 of 28 | 1 of 28 | 0 of 28 |
| Handed off although the documents cover it | at most 4 of 28 | 18 of 28 | 1 of 28 |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

With Claude, one target is missed: a message of random letters was not handed off, because the bot asked the customer what they meant. That is arguably the better reaction, but the target stays as it was set.

Twelve handoff questions are few. Even a perfect 12 of 12 is compatible with a true miss rate above 20%. Showing that it is below 5% takes about 60 such questions without a miss.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Share of conversations with a handoff | Yes, conversations and tickets are stored with their times |
| Time until a person answers a ticket | Partly. The replies are stored, but there is no report |
| Customer came back with the same question | No, this needs a review of samples |
| Customer found the answer useful | No, there is no feedback button |

## Launch plan

1. **Shadow.** Run it on past questions from the business. Continue when a person has read all answers and found no false statement.
2. **Limited.** Open it during support hours only, so every handoff is answered quickly. The team reads all conversations for two weeks.
3. **Open.** Run it all day. Go back a step after any answer that contradicts the documents.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| A document is out of date, so the bot is wrong with a source | The source is shown with the answer | Nobody is reminded to review documents |
| The quote is real, but the sentence built on it is wrong | Quotes and numbers are checked | The meaning of a sentence is not |
| The bot sends too much to people and saves no work | The accuracy report lists needless handoffs, 1 of 28 with Claude | The rate for real questions is unknown |

## Next steps

1. **Extend the test to 60 questions that need a person**, ideally real ones. The first results with Claude are good, but this is the limit that must hold, and it has the least evidence.
2. **Add a "Did this help?" button.** Without it, the main metric rests on guesses.
3. **Remind the team about open tickets**, because a forgotten one silently switches the bot off.
4. **Order lookup, read-only**, if handoffs show that order questions are the largest group.
