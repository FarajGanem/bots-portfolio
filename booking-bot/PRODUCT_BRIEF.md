# Booking bot: product brief

Books, moves and cancels appointments in a Telegram chat, and reminds customers.

- **Stage:** Working prototype. It has not run with a real Telegram account, a real Google Calendar or real customers.
- **Basis of this brief:** The code, the tests and public sources. No users were interviewed, so statements about users are assumptions.

## Problem

In a small salon, the person who takes bookings is also the person cutting hair. Messages wait, and each appointment takes several of them to arrange. Online booking pages solve part of this, but the customer has to leave the chat and search a calendar.

Missed appointments are the second problem. In healthcare, text reminders raised attendance [from 67.8% to 78.6%](https://pubmed.ncbi.nlm.nih.gov/24310741/) across seven studies. Whether a salon would see the same effect is an open question.

**The customer should be able to write as they would to a person, while the calendar stays as strict as a booking page.**

## Who it is for

| Person | What they need | Assumption to check first |
|---|---|---|
| Customer | A time that suits them, in a few taps | They prefer a chat to a booking page, and use Telegram |
| Owner | A full calendar without interruptions, and no surprises in it | They will let a bot offer times without asking first |
| Team member | Correct working hours, breaks and services | The owner keeps the settings up to date |

It fits one location with a few people and fixed service lengths. It does not fit medical appointments, deposits or group bookings.

## Scope

**Included:** booking, moving, cancelling, reminders, simple questions, notice to the owner, and an optional connection to Google Calendar.

**Left out on purpose:**

- **Payments and deposits.** They would help against missed appointments, but bring refunds, disputes and regulation.
- **Several people or services in one booking.** The rules become complicated for a case whose frequency is unknown.
- **Anything medical**, such as an allergic reaction. It goes straight to a person.

## Key decisions

| Decision | Why | What it costs |
|---|---|---|
| Claude has no tool that books. Only the customer's yes does | Even a complete misunderstanding cannot become a wrong appointment without the customer agreeing | One more tap for every booking |
| Free times appear as buttons, calculated by code | A model that lists times can invent one | The chat feels a little less natural |
| The confirmation text is written by code | The customer agrees to exactly what is saved | These texts are in English only |
| The time is checked again at the moment of booking | Two customers can look at the same free slot | Sometimes a customer has to choose again |
| If Google Calendar cannot be read, no times are offered | A missed booking can be made later. A double booking disappoints someone at the door | An outage at Google stops new bookings |

## Success metrics

**Main metric:** share of booking requests that end in a confirmed appointment without the owner's help.

**Limit that must hold:** no double bookings, and no appointment that the customer did not confirm.

### Before launch

Measured with `booking-bot eval` on [20 difficult messages](sample-data/eval/held_out.jsonl), and with automated tests. The targets are proposals.

| Metric | Target | Offline mode | With Claude |
|---|---|---|---|
| Everything understood correctly | at least 18 of 20 | 12 of 20 | 15 of 20 |
| What the customer wants | at least 19 of 20 | 15 of 20 | 19 of 20 |
| Right days | at least 12 of 13 | 8 of 13 | 9 of 13 |
| Double bookings when 12 connections want one slot | 0 | 0 | Same code |

The Claude results come from one run with Claude Opus 5.6 on 28 December 2026. The test set is small and was written for this project, so read them as a first signal and not as a promise.

**With Claude, two of three targets for understanding are missed.** It nearly always knows what the customer wants, but reads some periods differently from the label. For example, "Wednesday or Friday" also included the following week, and "Friday afternoon" ran until the end of the day. One message led to no search at all. No wrong booking can follow without the customer's yes, but some customers have to ask again.

The first message is only the start of a conversation. The test does not show how many customers give up halfway.

### After launch

| Metric | Can it be measured today? |
|---|---|
| Appointments, cancellations and requests for a person | Yes, all are stored |
| Share of conversations that end without a booking | Partly. The messages are stored, but there is no report |
| Missed appointments | **No. Nobody can mark that a customer did not come** |

Without the last one, the value of reminders cannot be shown.

## Launch plan

1. **The owner as customer.** A week of test bookings with a real Telegram account and a real calendar, including moves and cancellations.
2. **Regular customers.** Invite about ten. The owner reads every chat and compares the calendar at the end of each day.
3. **Everyone**, after two weeks without a wrong entry. The phone stays available.

## Risks

| Risk | Answer today | Still open |
|---|---|---|
| Customers do not use Telegram | None. The booking rules are separate from the Telegram part, so another channel can be added | **This could stop the product, so it should be checked first** |
| The owner deletes an appointment in Google Calendar, and the bot does not notice | The guide says to cancel in the chat | The time stays blocked, and the customer still gets a reminder |
| Fixed texts in English confuse other customers | Claude's own replies follow the customer's language | Buttons and confirmations do not |

## Next steps

1. **Ask ten small businesses which channel their customers use.** It takes days, and decides whether Telegram is the right start.
2. **Define what phrases such as "Friday afternoon" mean**, build that into the bot, and test whole conversations as well as first messages. This has to meet its target before regular customers are invited.
3. **Let the owner mark a missed appointment**, so the effect of reminders becomes visible.
4. **Notice changes made in Google Calendar**, because owners will make them there.
5. **Translate the fixed texts.**
