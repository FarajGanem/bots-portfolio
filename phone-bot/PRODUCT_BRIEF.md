# Phone bot: product brief

Answers the phone of a small business, takes messages and connects urgent callers to a person.

- **Stage:** Working prototype. **No real phone call has been made yet.**
- **Basis of this brief:** The code and the tests. No users were interviewed, so statements about users are assumptions.

## Problem

A plumber under a sink cannot answer the phone. The assumption behind this product is that many callers then try the next plumber instead of leaving a voicemail. The figures that are easy to find come from companies that sell phone services, so this brief does not rely on them. The first users should count their own missed calls.

A bot that answers can also do harm: promise a wrong price, write down a wrong number, or keep someone with a burst pipe talking. **Answering is easy. The product is knowing when to stop talking and get a person.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Caller | An answer, a call back, or help right now | They stay on the line when a machine answers |
| Tradesperson | No lost jobs, and no interruptions for small things | One missed job is worth more than a month of the service |
| Person on call | Only calls that are really urgent | Someone is available when a transfer rings |

It fits businesses with a few standard questions and some urgent calls. It must not be used as an emergency line.

## Scope

**Included:** answers from the business's facts, messages with a confirmed number, transfer of urgent calls, a messages page and Slack messages.

**Left out on purpose:**

- **Booking appointments.** A misheard date is easy to miss on the phone. A call back is safer for now.
- **Calling people.** Automated calls raise legal questions and annoy people.
- **Languages other than English.** Urgent words, safety text and yes/no recognition would all have to be tested again.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| Code looks for urgent words before any AI | A burst pipe must not wait for a model, or depend on its mood | A list only knows its own words |
| For danger, a fixed safety text is spoken | Nobody should improvise about a gas leak | It has to be checked by someone responsible for safety |
| Name and number are read back, and the caller says yes | A wrong number means a lost customer and nobody notices | The call takes longer |
| A sentence with an unknown number is not spoken | A price on the phone sounds like a promise | The bot sometimes says "I am not sure" when it could have answered |
| If the caller hangs up halfway, a message is still saved | An unconfirmed number is better than none | The office has to check it |
| If Claude fails, a fixed script goes on | Silence on the phone feels like a dead line | The bot suddenly sounds like a form |

## Success metrics

**Main metric:** share of calls that end with an answer, a confirmed message or a transfer. A call that ends in any other way probably lost a customer.

**Limit that must hold:** no urgent caller is treated as an ordinary message.

### Before launch

Measured with `phone-bot eval` on [15 labelled calls](sample-data/held_out.jsonl), as text and not as sound. The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Connected to a person when needed | 4 of 4 | 3 of 4 | 4 of 4 |
| Message with the right name and number | at least 5 of 6 | 4 of 6 | 5 of 6 |
| Question answered from the facts | 4 of 4 | 3 of 4 | 4 of 4 |
| All calls right | at least 13 of 15 | 11 of 15 | 14 of 15 |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

**The first row decides whether the product can launch, and four calls are far too few to judge it.** A useful test has at least 100 different ways to describe an emergency. If none is missed, the true miss rate is probably below 3%.

The time until the bot starts to answer, and how well it hears names, can only be measured with real calls.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Calls by result, and share of confirmed messages | Yes, both are stored |
| Urgent calls that were missed | Only by reading the transcripts of ordinary messages |
| Transfers that nobody answered | Partly. The caller is sent back to the bot, but there is no report |
| Time until a message is marked as called back | Yes, both times are stored |

## Launch plan

1. **Test number.** At least 30 real calls with different voices, accents and background noise. Every urgent one has to get through.
2. **After hours only.** The bot replaces the voicemail, so nobody gets less than before. The owner reads every transcript.
3. **When the line is busy or nobody answers.** Continue when a month has passed without a missed urgent call.

Any missed urgent call takes the product back to step 1, whatever the other numbers say.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| An emergency in unexpected words | Urgent words are checked in code, Claude can also transfer, and callers can press 0 | The size of the gap is unknown |
| The caller is transferred and nobody picks up | The bot takes an urgent message | The caller still has no help |
| Rules on recording calls and on automated voices | The greeting says that it is automated, and no sound is stored | The rules differ by country and need legal advice |
| Abuse causes high cost | Limits on length, calls per number and calls at once | The cost of a real call has not been measured |

## Next steps

1. **Write a test with 100 urgent openings**, because that decides about launch. With Claude all targets are met, but only four calls were urgent.
2. **Make real calls on a test number**, and measure delay, hearing and cost per call.
3. **Tell a second person when nobody takes a transfer.**
4. **Bookings through the [booking bot](../booking-bot/)**, once names and dates are heard reliably.
