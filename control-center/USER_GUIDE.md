# Control center: user guide

[עברית](USER_GUIDE.he.md)

## Set it up

1. **Install.** Follow "Try it" in the [README](README.md). `control-center setup` installs every bot.
2. **Start** with `control-center start` and open http://127.0.0.1:8700. Keep the terminal window open.
3. **Add your Claude API key or OpenRouter key** under **Claude and costs**, and set a monthly budget. It starts at $10. Without a key, all bots run in offline mode.
4. **Fill in each bot's settings** on its page. A bot marked **Needs setup** is missing something, such as the Telegram token.
5. **Use your own files.** The bots start with the sample companies. Under Settings, enter the path of your own settings file or documents. A path is read from the bot's folder unless it is complete, such as `/home/me/shop/settings.toml`.

Restart a running service after changing its settings.

## Daily use

| You want to | Do this |
|---|---|
| See what waits for you | **Needs you** on the overview |
| Handle an item | Its blue button, or open the bot |
| Hide an item | **Dismiss**. It returns only if the reason changes |
| Give a bot work | Open the bot, choose a task and press **Run** |
| Get the result | The run page, or **Files** on the bot's page |
| Find out why something failed | The run page, or **Log** on the bot's page |
| Stop spending | Clear **Use Claude** for a bot and save. It applies at once |
| Stop everything | **Stop everything**, twice. Nothing starts again until you start it |

| State | Meaning |
|---|---|
| Ready | Works when you give it a task |
| Running | The service is on and answers |
| Restarting | It stopped by itself and is being started again |
| Not responding | It runs but does not answer |
| Failed | It stopped five times in a row. Read the message, fix it and start it |
| Needs setup | A required setting is missing |

## What it can do

- Run any number of bots, each in its own environment.
- Restart services that crash, and resume them when the control center starts.
- Keep a history of tasks with their results.
- Set one budget for all bots and one for each bot. They start again on the first of the month, UTC.
- Go on without Claude when a budget is used up, for bots that have an offline mode.

## What it cannot do

- **Run when the computer is off or asleep.** For a bot that must always answer, use a computer that stays on.
- **Be opened from another device.** It has no sign-in, so it answers only on the computer it runs on.
- **Start tasks on a schedule.** Tasks start when you press Run.
- **Send alerts.** Problems appear on the page, not by email or phone.
- **Give people different rights.** Everyone who opens it can do everything.
- **Keep a budget to the cent.** A request that has started is finished. With several at once, spending can pass the limit by their cost.
- **Run two tasks of one bot at the same time.** A task may take 30 minutes.
- **Count what happens elsewhere.** A bot you start by hand uses its own key and its own database, so its cost and data do not appear here.
- **Delete old files.** Uploads and results stay until you remove them.

## Privacy

- Everything is in the `data` folder, unencrypted: settings and keys in `settings.json`, databases, uploads and results. On Linux and macOS only your user account can read `settings.json`. Do not share the folder or put it in Git. The included `.gitignore` leaves it out.
- With Claude on, bots send their content to the Claude API. The guide of each bot says what. The control center stores the number of tokens, not the content.
- To erase everything, stop the control center and delete `data`.

## Troubleshooting

| You see | Do this |
|---|---|
| `Not installed` | Run `control-center setup` |
| `port 8000 is used by another program` | Stop the other program. It is often the same bot, started by hand |
| `The control center is already running` | Use the one that is open, or stop it first |
| `Port 8700 is in use` | Add `--port 8701` |
| `Not connected` with a file name | Correct the `bot.toml` that is named |
| The status command failed | Open the bot's settings. A path to a file is often wrong |
| The support bot keeps restarting | Check the Telegram token and the internet connection |
| Answers became simpler | The budget may be used up. Look at **Claude and costs** |
