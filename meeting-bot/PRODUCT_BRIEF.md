# Meeting bot: product brief

Turns a meeting transcript into minutes and a task list, with the sentence behind every task.

- **Stage:** Working prototype, tried on invented meetings only.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

People leave a meeting with different ideas of who promised what. Meeting tools already offer automatic summaries, so a summary alone is not a reason to build a product. The gap is trust. In a [small study of AI meeting recaps](https://arxiv.org/pdf/2307.15793v3) with seven Microsoft employees, all of them used the option to see the context behind a highlight, and several asked for a link to the full transcript or video.

**The product is not the summary. It is a task list that can be checked in seconds.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| The person who writes the minutes | A nearly finished draft that is quick to check | Checking is faster than writing, also for a long meeting |
| Everyone who took on a task | A clear task with a date, and the words they used | They accept a task sooner when they see their own sentence |
| Someone who was absent | Decisions and open questions on one page | They read minutes at all |

It fits teams that already have transcripts with speaker names. It does not fit meetings where several people share one microphone.

## Scope

**Included:** transcripts from Teams, Zoom and text files, tasks with owners and dates, decisions, open questions, a CSV file and a calendar file.

**Left out on purpose:**

- **Recording or joining calls.** Meeting tools do this already, and it brings difficult questions about consent.
- **Sending tasks to people.** A wrong task that arrives in someone's inbox is much harder to take back than a line in a draft.
- **Direct connections to task tools.** A CSV file reaches many of them at no extra cost.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| No quote, no task | An invented task damages trust in all the others | A real task is lost if Claude quotes it inexactly. The minutes say how many items were left out |
| Code calculates dates from the spoken words | "Next Friday" is calendar maths, which a model can get wrong | One fixed reading: "next Friday" is always the Friday of the following week |
| Doubts get their own section, "Check these" | A missing owner is useful information. A guessed one is a mistake | The minutes look less finished |
| Only people who spoke can own a task | The transcript only lists the people who spoke, so other names cannot be checked | Tasks for absent people have to be assigned by hand |
| The result is files, not an app | Nothing to install for the readers, and no copy kept elsewhere | No reminders, and no view across meetings |

## Success metrics

**Main metric:** minutes from the end of the meeting until the minutes are sent, including checking.

**Limit that must hold:** no task is given to the wrong person without a warning.

Missed tasks deserve more attention than false ones. A false task is visible, and its quote exposes it. A missed task leaves no trace, so the reader cannot notice it.

### Before launch

Measured with `meeting-bot eval` on [two meetings with natural speech](sample-data/held-out/). The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Tasks found | at least 9 of 10 | 2 of 10 | 10 of 10 |
| Right owner, of the tasks found | all | 2 of 2 | 10 of 10 |
| Right date, of the tasks found | all | 2 of 2 | 9 of 10 |
| False tasks | at most 1 | 2 | 0 |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

With Claude, one target is missed: one due date was left empty although it was said. In the three tidy meetings, all 12 tasks, owners and dates were right in both modes.

Ten tasks from two invented meetings can show that something is broken. They cannot show that it is reliable.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Items left out because the quote did not match | Yes, the number is in every set of minutes |
| Tasks changed or deleted before sending | No, the bot does not see the edited file |
| Tasks that a person had to add | No, and this is the most important gap |

## Launch plan

1. **Old meetings.** Compare the result with minutes that a person wrote. Read every missed task to see what kind of sentence causes it.
2. **One team, one weekly meeting.** The usual writer starts from the draft and notes what they changed.
3. **More meetings**, when the writer needs less time than before for four weeks in a row.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| The quote is real but misunderstood | The quote is next to the task, and the guide says to read the minutes before sending | Whether people really check |
| The transcript is wrong | Nothing is corrected silently | Misheard names lead to missing owners |
| Participants did not agree to the processing | The guide says to ask them | The bot cannot check this |

## Next steps

1. **Add longer and messier meetings to the test.** The first run with Claude found every task, so this test is now too easy to show where the bot fails.
2. **Show sentences that might be tasks** but were left out. This makes missed tasks visible.
3. **Compare the edited minutes with the draft**, to learn from every correction.
4. **Connect one task tool**, only after corrections have become rare.
