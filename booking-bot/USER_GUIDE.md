# Booking bot: user guide

[עברית](USER_GUIDE.he.md)

## Set it up for your business

1. **Copy `sample-data/settings.toml`** and change the services, prices, team, opening hours and rules. Under `facts`, write what the bot may tell customers.
2. **Create a Telegram bot** with [@BotFather](https://t.me/BotFather) and copy `.env.example` to `.env`. Fill in `TELEGRAM_BOT_TOKEN`, `ANTHROPIC_API_KEY` and `BOOKING_BOT_SETTINGS`. An OpenRouter key works too, as `OPENROUTER_API_KEY`.
3. **Start it:**

```bash
booking-bot telegram
```

4. **Get notifications.** Send `/id` to the bot from your own account, put the number in `OWNER_CHAT_ID` and restart.

### Connect Google Calendar

1. In the Google Cloud console, enable the Google Calendar API and create a service account with a JSON key. Keep the key outside the project folder.
2. In Google Calendar, share each team member's calendar with the service account's address and allow it to **make changes to events**.
3. Put the calendar's id in `calendar` under that person in `settings.toml`, and the path of the key in `GOOGLE_KEY_FILE`.
4. Install the extra part and restart:

```bash
pip install -e ".[google]"
```

## Daily use

| Command | What it shows |
|---|---|
| `booking-bot agenda` | Appointments of the next 7 days |
| `booking-bot agenda --day 2027-02-01 --days 1` | One day |
| `booking-bot status` | Counts, and customers waiting for a person |
| `booking-bot resolve 3` | Marks request 3 as answered |

When a customer needs a person, you get a message with a link to write to them.

## What it can do

- Book, move and cancel, with a confirmation each time.
- Offer the nearest times when nothing fits, and share work between team members.
- Remind customers 24 and 2 hours before. You can change this under `reminders_hours`.
- Answer simple questions from `facts`, in the customer's language, when Claude is connected.

## What it cannot do

- **Take payments or deposits.**
- **Book several people or services at once.** Each one is its own appointment.
- **Show buttons and confirmations in other languages.** Claude's own replies follow the customer's language, but the texts written by code are in English.
- **Notice when you delete or move its event in Google Calendar.** The time stays blocked and the customer still gets a reminder. Let the customer cancel in the chat.
- **Stop someone from booking and not showing up.** `max_active` limits how many appointments one customer can have.
- **Handle anything medical or urgent.** Words such as "allergic" or "burning" go straight to a person. Add your own under `ask_a_person`.

There is one small gap with Google Calendar: if you add an event in the same second that a customer confirms, both can end up in the calendar.

### Offline mode

Without a key the bot understands short English requests such as "beard trim tomorrow after 5". It got 12 of 20 difficult messages completely right. It passes other questions to a person and does not answer from `facts`.

## Privacy and cost

- With Claude connected, the customer's messages and their appointments are sent to the Claude API. Their name is not sent unless they write it. The default model, Claude Opus 5.6, requires Anthropic to keep data for 30 days.
- Names, messages and appointments are stored unencrypted in `booking-bot.db` and are not deleted automatically.
- One customer message usually takes two paid calls to Claude, and at most six. Buttons, confirmations and reminders are free.
