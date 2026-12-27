# Lead bot: user guide

[עברית](USER_GUIDE.he.md)

## Set it up for your company

1. **Copy `sample-data/settings.toml`** and edit your products, countries, salespeople, points and limits. Write the facts a reply may mention under `facts`. Drafts written by Claude may not state other numbers.
2. **Fill in `.env`** with `LEAD_BOT_SECRET`, `DASHBOARD_PASSWORD` and `ANTHROPIC_API_KEY`. An OpenRouter key works too, as `OPENROUTER_API_KEY`.
3. **Start it:**

```bash
lead-bot --settings my-company/settings.toml serve
```

The inbox opens at http://127.0.0.1:8000. The user name is `sales`.

### Connect your website form

Your website's server sends each submission as JSON to `POST /leads`:

```python
import hashlib, hmac, json, time
import httpx

body = json.dumps(
    {
        "id": "form-1001",  # unique per submission
        "name": "Helen Moss",
        "email": "helen@example.com",
        "company": "Brightmill",  # optional
        "country": "United Kingdom",  # optional
        "message": "We need desks for 20 people.",
    }
).encode()
timestamp = str(int(time.time()))
signature = hmac.new(SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
httpx.post(
    "https://leads.example.com/leads",
    content=body,
    headers={"X-Timestamp": timestamp, "X-Signature": signature},
)
```

Sign on the server, never in the visitor's browser, because the secret would be visible there. The answer `202` means the lead is saved.

To receive leads from the internet, run the bot behind a web server that provides HTTPS and limits the number of requests. The bot does neither itself.

### Import a list

```bash
lead-bot --settings my-company/settings.toml import leads.csv
```

The file needs the columns `name, email, company, country, message`. Importing it again adds only new rows.

## Daily use

1. Open the inbox. Hot leads are on top, and a hot lead that waits more than an hour is shown as late.
2. Open a lead to see the message, the reasons for its score and the draft.
3. Edit the draft, copy it into your email and choose **Mark as answered**. The text you leave in the box is saved.

| Priority | Meaning |
|---|---|
| Hot | 70 points or more. Announced in Slack if you set `NOTIFY_WEBHOOK_URL` |
| Warm | 35 to 69 points, or it is unclear what the person needs |
| Cold | Fewer than 35 points |
| Not a lead | Support, job request, sales pitch or spam. Goes to the fallback person |

## What it can do

- Read messages in many languages and reply in the same one when Claude is on.
- Keep a customer with the same salesperson, recognised by email address.
- Keep working without Claude, with simpler reading and a standard reply.

## What it cannot do

- **Send email.** You copy the reply and send it yourself.
- **Update a CRM.** Leads live in its own database.
- **Reassign a lead** in the inbox, or give each salesperson a separate login. Everyone with the password sees every lead.
- **Convert currencies.** 20,000 counts the same in pounds and euros.
- **Look up a company.** It knows only what the form says.
- **Show more than the latest 500 leads.**
- **Be a fair judge on its own.** The score only follows your rules. Look at the cold leads and "Not a lead" once a week to see what it got wrong.

### Offline mode

Without an API key the bot looks for English words and numbers. On 15 difficult test messages it got the priority right in 7. Leads in other languages usually come out as warm with a note that a person should look. The reply is a standard English text that asks for missing details.

## Privacy and cost

- With Claude on, the name, company, country and message of each lead are sent to the Claude API. The email address is not. The default model, Claude Opus 5.6, needs 30-day data retention at Anthropic.
- Slack messages contain the name, company and summary of hot leads.
- Leads are stored unencrypted in `lead-bot.db`. There is no automatic deletion, so plan one if privacy law requires it.
- Each lead is one paid API call. You can choose a cheaper model with `LEAD_BOT_MODEL`.

## Check it before you rely on it

Label 20 or more of your past messages in the format of `sample-data/labelled-held-out.jsonl` and run:

```bash
lead-bot --settings my-company/settings.toml eval my-messages.jsonl
```

## Troubleshooting

| You see | Do this |
|---|---|
| `401` when sending a lead | Check that both sides use the same secret, that the signed bytes are the sent bytes, and that the server clock is right |
| `422` when sending a lead | The answer names the field that is wrong. Unknown fields are refused |
| Everything goes to the fallback person | Check that products and countries under `[[people]]` cover the leads, and that nobody is at `max_open` |
| A lead stays at "Reading" | Restart the bot. The log shows why it failed |
