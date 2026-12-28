# Connect a bot

A bot connects with two things: a `bot.toml` file in its folder, and a command that prints its status. The bot does not import anything from the control center, so it can be written in any language and still works on its own.

## bot.toml

```toml
contract = 1
name = "stock-bot"                 # same as the folder name
title = "Stock bot"
description = "Warns when a product is about to run out."
command = "stock-bot"              # program in the bot's own .venv
offline_flag = "--offline"         # optional, added right after the command when Claude is off
env = { DATABASE_FILE = "{data}/stock.db" }        # optional, fixed environment variables
demo = [["import", "sample-data/stock.csv"]]       # optional, commands that load sample data

[[settings]]                       # optional, a field on the bot's page, passed as an environment variable
name = "SHOP_TOKEN"
label = "Shop token"
help = "From your shop's settings page."
required = true                    # the service does not start without it
secret = true                      # never shown again after saving
generate = false                   # true makes a random value when it is empty
default = ""

[service]                          # optional, one program that keeps running
label = "Stock page"
args = ["serve", "--port", "{port}"]
port = 8040                        # optional, unique between bots
health = "/health"                 # optional, must answer 200
page = "/"                         # optional, adds an Open button

[status]
args = ["status", "--json"]

[[tasks]]                          # optional, something a person starts
id = "import"
label = "Import a stock list"
help = "Columns: product, amount."
args = ["import", "{file}", ["--date", "{date}"]]

[[tasks.inputs]]
name = "file"
label = "CSV file"
type = "file"                      # text, choice, file or files
accept = ".csv"

[[tasks.inputs]]
name = "date"
label = "Date"
required = false
```

These values can be used in `args` and `env`:

| Value | Meaning |
|---|---|
| `{data}` | The bot's private folder. Databases belong here |
| `{output}` | `{data}/output`. Files written here can be downloaded from the bot's page |
| `{port}` | The port under `[service]` |
| `{SHOP_TOKEN}` | Any setting, by name |
| `{file}` | Any input of the task, by name |

- Each value stays a single argument, and no shell is involved.
- A list inside `args`, such as `["--date", "{date}"]`, is left out when its value is empty.
- An input of type `files` needs `folder = "some-folder"`. The uploads stay there, and the value is the path of that folder.
- An input of type `choice` needs `choices = ["a", "b"]`.
- Commands run in the bot's folder. Exit code 0 means success, and everything printed is shown to the person.

## The status command

It prints one line of JSON:

```json
{
  "ok": true,
  "mode": "offline",
  "counts": [{"label": "low", "value": 2}],
  "attention": [
    {
      "id": "low-desk-lamp",
      "title": "Desk lamp: 3 left",
      "detail": "About 4 days at the current pace.",
      "at": "2026-12-26T09:30:00+00:00",
      "page": "/products/12",
      "action": {"task": "order", "inputs": {"product": "12"}, "label": "Order more"}
    }
  ]
}
```

`detail`, `at`, `page` and `action` are optional. `page` becomes an Open button while the service runs. `action` becomes a button that starts one of the bot's tasks.

The command must:

- finish within 10 seconds, also when the service is stopped or no data exists yet
- only read, need no key and make no network calls
- never print secrets
- keep the `id` of an item stable, and change it when the reason changes, because people can dismiss items

Leave out the `action` for anything risky. The invoice bot offers one-click approval only for mild findings, not for a changed bank account.

## Claude

When Claude is on, the bot receives `ANTHROPIC_BASE_URL` and a stand-in `ANTHROPIC_API_KEY`. The official SDK reads both, so `anthropic.Anthropic()` is all the bot needs. `/v1/messages` works with and without streaming, and so does token counting. Batches, files and other addresses are refused, because their cost would not be counted.

When a budget is used up, requests fail with a 403 `permission_error`. Handle it like any other API error, for example by switching to offline mode.

If the saved key is an OpenRouter key, the control center translates each request for OpenRouter. The bot notices no difference.

When Claude is off, the key is empty. A setting named `ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY` in `bot.toml` is ignored, because the control center has one place for the key.

## Check it

```bash
control-center setup
control-center check ../stock-bot
```

The check reads `bot.toml`, runs the status command with empty data, and starts and stops the service if no required setting is missing.
