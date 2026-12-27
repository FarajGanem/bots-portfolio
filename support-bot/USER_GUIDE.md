# Support bot: user guide

[עברית](USER_GUIDE.he.md)

## Set it up for your business

1. **Write your documents.** Put Markdown files in one folder. Start each file with a `# Title` and give each topic its own `## Heading`. The bot answers from one or more of these sections, so keep each one short and complete. Headings must be unique within a file.
2. **Edit `business.toml`.** Set the business name, the team's hours and the words that must always go to a person.
3. **Create the Telegram bot.** Message [@BotFather](https://t.me/BotFather), send `/newbot` and put the token in `.env` as `TELEGRAM_BOT_TOKEN`.
4. **Connect the team.** Create a Telegram group, add the bot, send `/id` there and put the number in `.env` as `AGENT_CHAT_ID`.
5. **Add a Claude API key** to `.env` as `ANTHROPIC_API_KEY`. An OpenRouter key works too, as `OPENROUTER_API_KEY`.
6. **Point to your files** with `KNOWLEDGE_DIR` and `BUSINESS_FILE` in `.env`, then run `support-bot telegram`.

Restart the bot after changing documents or settings.

## Daily use

| Who | Does what | Result |
|---|---|---|
| Customer | Writes a question | Gets an answer with its source, or a ticket is opened |
| Customer | Sends `/human` | A ticket is opened at once |
| Agent | Replies to a ticket message in the group | The customer receives the reply |
| Agent | Replies `/close` to a ticket message | The bot takes the conversation back |

While a ticket is open the bot does not answer that customer. Every message goes to the group instead, so remember to close tickets.

## What it can do

- Answer from up to about 100,000 characters of documents in full. Above that, it picks the 12 most relevant sections or fewer for each question.
- Remember the last six messages, so follow-up questions work when Claude is on.
- Serve several customers at once. A slow answer to one does not delay the others.
- Keep conversations and open tickets after a restart.

## What it cannot do

- **Look up an order or change anything.** It has no access to your shop system. Such requests go to the team.
- **Read photos, files or voice messages.** It asks the customer to write instead. Agents can send text only.
- **Do arithmetic for the customer.** An answer with a number that is not in the documents, such as a calculated return date, is handed off.
- **Read very long messages.** Above 1,500 characters it asks for a shorter question. It also asks customers to slow down after 15 messages in a minute.
- **Know that a document is out of date.** It repeats what the document says.

### Offline mode

Without an API key, or when Claude is unavailable, the bot quotes the best matching section word for word. In our test it handed off all 12 questions that needed a person, but it also handed off 18 of the 28 it could have answered. It works best with short questions that use the same words as your documents. It treats every message on its own, answers only one part of a two-part question, and does not translate. Add your customers' words under `[synonyms]` in `business.toml` to improve it.

## Check it before customers do

Write 20 to 40 real customer questions in the format of `sample-data/eval/held_out.jsonl` and run:

```bash
support-bot eval my-questions.jsonl
```

Look first at "Answered anyway". Those are questions a person should have received.

## Privacy and cost

- With Claude on, customer messages and your documents are sent to the Claude API. The default model, Claude Opus 5.6, needs 30-day data retention at Anthropic. Tell your customers they are talking to a bot; the welcome message already does.
- Conversations are stored unencrypted in `support-bot.db`. Delete the file to erase them.
- Each answer is a paid API call. The documents are cached between calls to lower the price. You can choose a cheaper model with `SUPPORT_BOT_MODEL`. Run the accuracy test again after changing it.

## Troubleshooting

| You see | Do this |
|---|---|
| `TELEGRAM_BOT_TOKEN is not set` | Add the token to `.env` in the folder you run the bot from |
| Tickets do not reach the group | Check `AGENT_CHAT_ID`, including its minus sign, and that the bot is a member |
| `Not delivered` in the group | The customer blocked the bot |
| `The Claude API rejected the key` | Create a new key. Until then the bot answers in offline mode |
| `Headings must be unique within a file` | Rename one of the headings listed in the message |
