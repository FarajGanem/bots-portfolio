# Phone bot: user guide

[עברית](USER_GUIDE.he.md)

## 1. Describe your business

Copy `sample-data/settings.toml`, change it, and put its path in `.env` as `PHONE_BOT_SETTINGS`.

| Part | What to write |
|---|---|
| `greeting` | The first sentence. Keep the word "automated", so callers know that this is not a person |
| `facts` | Everything the bot may tell callers. It should not answer from anything else |
| `[urgent]` | Words that connect a caller to a person at once. Use the words your callers use |
| `[danger]` | Words that start a fixed safety text. Check this text with somebody responsible for safety |
| `[limits]` | Length and number of calls, and how long transcripts are kept |
| `[[answers]]` | Fixed answers for when Claude is not connected |

Try it with `phone-bot serve` and `phone-bot call` before you connect a number.

## 2. Connect a phone number

You need a [Twilio](https://www.twilio.com/docs/voice/conversationrelay) account with a phone number, and a server with an HTTPS address. Twilio charges for the number, the minutes and the speech service. Claude is charged separately.

1. In the Twilio console, open the voice settings and accept the **Predictive and Generative AI/ML Features Addendum**. Without it, calls fail.
2. Fill in `.env`:

| Setting | Meaning |
|---|---|
| `TWILIO_AUTH_TOKEN` | From the Twilio console |
| `PUBLIC_URL` | Address of your server, such as `https://phone.example.com` |
| `DASHBOARD_PASSWORD` | For the messages page. The user name is `office` |
| `TRANSFER_NUMBER` | Phone of the person on call, with country code |
| `ANTHROPIC_API_KEY` | For free conversation. `OPENROUTER_API_KEY` works too. Without either one the bot follows the script |
| `NOTIFY_WEBHOOK_URL` | Optional Slack webhook that announces each message |

3. Run `phone-bot serve` and forward your HTTPS address to port 8030, including WebSockets.
4. In the settings of the phone number, under "A call comes in", choose **Webhook**, enter `https://phone.example.com/voice` and choose **HTTP POST**.
5. Call the number. Try a question, a message and an urgent word, and check that the transfer rings.

## Daily use

The messages page shows who to call back, with urgent messages marked. Press **Called back** when it is done. Below are the latest calls with their text.

| Label | Meaning |
|---|---|
| Not confirmed | The caller hung up before saying yes. Check the name and number |
| Urgent | The caller used an urgent word, or nobody picked up the transfer |

The same from the terminal: `phone-bot messages`, `phone-bot done 3` and `phone-bot status`.

Callers can interrupt the bot at any time, and press 0 for a person.

## What it can do

- Answer questions from your facts, and take a message in the same call.
- Understand numbers said as "oh two oh, double seven".
- Correct a name or number before it is saved.
- Take a call back when nobody picks up the transfer.

## What it cannot do

- **Replace an emergency service.** It recognizes the words in your list, not every way to describe a danger. In the test, the script missed one of four callers who needed a person.
- **Speak other languages out of the box.** Its fixed sentences and yes/no recognition are English.
- **Guarantee a correct answer.** Code checks numbers, but not every word. A wrong sentence without a number can still be spoken.
- **Hear perfectly.** Names are often misheard on the phone. That is why the number is read back.
- **Book appointments or take payments.** It leaves a message.
- **Call anybody.** It only answers calls.

It has not been tried with a real phone call yet. Test it on a second number before you move your main number to it.

## Privacy

- The bot stores the text of calls, not the sound. Calls and finished messages are deleted after 30 days, when the bot starts. Open messages stay.
- Twilio and its speech providers process the voice. With Claude connected, the text goes to the Claude API. The default model, Claude Opus 5.6, requires that Anthropic keeps data for 30 days.
- In many countries you must tell callers that they speak with a machine, and that the call is written down. Check the rules that apply to you, and add it to the greeting.

## If something goes wrong

| Problem | What to do |
|---|---|
| Twilio reports error 403 | `PUBLIC_URL` must be exactly the address in the Twilio console, and the token must be from the same account |
| The caller hears "something went wrong" | Check that the addendum is accepted and that WebSockets are forwarded |
| Callers hear a busy tone | The number reached `calls_per_number` for the day |
| The bot suddenly sounds like a form | Claude is not available, and the script took over. The log says why |
