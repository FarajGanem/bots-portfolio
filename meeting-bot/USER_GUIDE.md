# Meeting bot: user guide

[עברית](USER_GUIDE.he.md)

## Set it up

Add your Claude API key to `.env` as `ANTHROPIC_API_KEY`. An OpenRouter key works too, as `OPENROUTER_API_KEY`. Nothing else is needed.

## Write the minutes

1. Save the transcript from your meeting tool as `.vtt` or `.txt`.
2. Run:

```bash
meeting-bot write "2026-12-01 team sync.vtt"
```

The meeting date comes from the file name. If it is not there, add `--date 2026-12-01`. Use `--title` to choose a title and `--output` for another folder. Writing the same file again replaces its earlier output.

| File | Use it for |
|---|---|
| `....md` | Minutes to read or paste into a document |
| `...-tasks.csv` | Opening in Excel or importing into a task tool |
| `....ics` | Adding due dates to Outlook, Google Calendar or Apple Calendar |

3. Read "Check these" before you share the minutes. Those tasks lack an owner or a clear date, or were tentative.

## Transcript formats

These all work, in any language that is written with letters:

```text
<v Ana Ruiz>Hello.</v>            Teams (.vtt)
Ana Ruiz: Hello.                  Zoom (.vtt), .srt and text files
[00:01:02] Ana Ruiz: Hello.       Text with times
```

A name and time on one line with the words below it, `Ana Ruiz   1:02`, works too. Word files do not. Save them as text first.

## How dates are understood

| Said on Tuesday, 1 December 2026 | Becomes |
|---|---|
| by Thursday | Thursday, 3 December |
| on Tuesday | The following Tuesday, 8 December |
| next Friday | Friday of the next calendar week, 11 December |
| this week, end of the week | Friday, 4 December |
| next week | Friday, 11 December |
| end of the month | 31 December |
| January 12 | 12 January 2027 |
| soon, after the holidays | No date, listed under "Check these" |

Some people use "next Friday" for the coming Friday. Check those dates.

## What it can do

- Find tasks, decisions and open questions, and write a short summary, when Claude is on.
- Work with meetings in other languages when Claude is on. The headings stay in English.
- Handle transcripts of up to a million characters.

## What it cannot do

- **Listen to audio or join a call.** It needs a transcript.
- **Know who is speaking when the transcript does not.** A file without names is refused. Several people who share one microphone appear as one person.
- **Give a task to someone who did not speak.** Their name is mentioned under "Check these" and the owner stays empty.
- **Repair a bad transcript.** A misheard name or number is copied as it is.
- **Understand working hours or holidays.** A due date can fall on a day off.
- **Send tasks or reminders.** It writes files and nothing else.

A quote proves that the sentence was said. It does not prove that the bot understood it, so read the minutes before you send them.

### Offline mode

Without an API key the bot looks for English phrases such as "I'll ..." and "Ana, can you ...". It writes no summary. In our test with natural speech it found 2 of 10 tasks and added 2 false ones. Use it only to try the program.

## Privacy and cost

- With Claude on, the whole transcript is sent to the Claude API. The default model, Claude Opus 5.6, needs 30-day data retention at Anthropic. Make sure the participants agree.
- The bot keeps no copy apart from the files it writes.
- Each meeting is one paid API call, and long meetings cost more. You can choose a cheaper model with `MEETING_BOT_MODEL`.

## Check it before you rely on it

Take a few past meetings, list their real tasks in the format of `sample-data/held-out/expected.json` and run:

```bash
meeting-bot eval my-meetings
```

## Troubleshooting

| You see | Do this |
|---|---|
| `When was the meeting?` | Add `--date`, or put the date in the file name |
| `no speaker names were found` | Export the transcript with names |
| `the file is not saved as UTF-8 text` | Open it in a text editor and save it as UTF-8 |
| `the Claude API rejected the key` | Create a new key and update `.env` |
