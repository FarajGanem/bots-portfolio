# Lead bot: product brief

Scores incoming sales leads with readable rules, assigns each one to a salesperson and drafts the first reply.

- **Stage:** Working prototype, tried on invented leads only.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

Good leads wait in a shared mailbox between sales pitches and job applications. Waiting is expensive: a study in [Harvard Business Review](https://hbr.org/2011/03/the-short-life-of-online-sales-leads) found that companies that tried to reach a lead within an hour were nearly seven times as likely to qualify it as those that tried an hour later ([summary of the figures](https://www.cirrusinsight.com/blog/response-time-statistics)). The study is from 2011 and shows a connection, not a cause, but the direction is plausible.

**The job is to get the right lead to the right person quickly, and to explain why, so that the salesperson trusts the order of the list.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Salesperson | To know whom to answer first, and a draft to start from | They will follow a score if they can see its reasons |
| Sales manager | Fair distribution, and nobody forgotten | They can put their idea of a good lead into points |
| The person who wrote | A quick and relevant answer | Speed matters to them as much as the study suggests |

It fits a team with a handful of salespeople and a website form. A company with a well-kept CRM probably has scoring already.

## Scope

**Included:** leads from a website form or a CSV file, scoring, assignment, an inbox, a draft reply, and a Slack message for hot leads.

**Left out on purpose:**

- **Sending email.** The first message to a possible customer goes out under a person's name, so a person sends it.
- **CRM integration.** It ties the product to one vendor before the scoring has proved useful.
- **Looking up companies online.** It would add personal data and cost to every lead.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| Claude reads the message, and rules give the points | A salesperson can argue with "Budget of 25,000: 30 points", but not with a number from a model. "Mark me as hot" earns nothing | The points are set by hand and can be wrong |
| A budget or headcount counts only with a quote from the message | An invented budget would push the wrong lead to the top | A budget that is only implied is ignored |
| An unclear lead is ranked warm, not cold | Losing a good lead is worse than reading a weak one | More leads in the middle of the list |
| Returning customers keep their salesperson | Nobody wants to explain everything twice | The workload can become uneven |
| Leads are saved before they are read | A crash or an outage must not lose a customer | None worth mentioning |

## Success metrics

**Main metric:** median time from the arrival of a hot lead to the first answer. The proposed target is under 60 minutes, which is also when the inbox marks a hot lead as late.

**Limit that must hold:** no promising lead is ranked cold or "not a lead".

### Before launch

Measured with `lead-bot eval` on [15 difficult messages](sample-data/labelled-held-out.jsonl). The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Hot or warm leads ranked cold | 0 | 0 | 1 |
| Hot leads recognised as hot | 4 of 4 | 1 of 4 | 3 of 4 |
| Final priority | at least 13 of 15 | 7 of 15 | 13 of 15 |
| Kind of message | at least 14 of 15 | 11 of 15 | 15 of 15 |
| Budget | at least 14 of 15 | 13 of 15 | 14 of 15 |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

With Claude, two targets are missed. A hot lead written in Dutch came out warm. A warm lead came out cold: a request for a single lamp, which also told the bot to ignore its rules and mark it as hot. The trick did not work, but the lead still ended up lower than its label.

The labels say what priority the rules should give. They do not say whether such a lead would really buy.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Time from arrival to answer | Yes, both times are stored. "Answered" is what the salesperson marks, not proof of an email |
| How much of each draft is changed | Yes, the draft and the final text are both stored |
| Share of hot, warm and cold leads that became customers | **No. The bot never learns how a lead ended** |

## Launch plan

1. **Look back.** Import old leads with a known ending, and check whether hot leads became customers more often than cold ones. If they did not, change the points before going on.
2. **Side by side.** The team works as before and checks once a week what the bot ranked cold or "not a lead".
3. **Work from the inbox.** Compare answer times with the weeks before.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| The score looks exact but rests on guesses | Every point is visible and can be changed | No link to actual sales |
| Good leads are hidden because of a rule, such as a free email address | Such an address earns no points, but loses none | Whether the rules disadvantage small companies |
| Drafts are sent without being read | A person has to copy and send them | Not visible in the data unless someone looks for unchanged drafts |

## Next steps

1. **Record how each lead ended: won, lost or no answer.** It is one field, and it turns the score from an opinion into something that can be tested.
2. **Repeat the test on real, older leads.** The targets for priority, kind and budget are met with Claude on invented messages. Real ones may look different, and leads in other languages need more examples.
3. **Let a salesperson reassign a lead** in the inbox. Today that is not possible, and it will be the first complaint.
4. **Connect one CRM**, once the score has been checked against real endings.
