# Business bots built with Claude

Working bots that take over routine office tasks. Each one solves a clear business problem, runs in a few minutes on invented sample data, and comes with automated tests and a user guide that states its limits.

[![Tests](https://github.com/FarajGanem/bots-portfolio/actions/workflows/tests.yml/badge.svg)](https://github.com/FarajGanem/bots-portfolio/actions/workflows/tests.yml)

| Bot | What it does | What you get |
|---|---|---|
| [Support bot](support-bot/) | Answers customers on Telegram from the business's own documents | Answers with a source, and a handoff to a person when it is not sure |
| [Invoice bot](invoice-bot/) | Reads invoices from PDFs and photos, and checks sums, duplicates and bank accounts | An Excel report that says what is ready to pay and why the rest is not |
| [Lead bot](lead-bot/) | Scores incoming sales leads and assigns each one to the right salesperson | An inbox with the reasons for each score and a draft reply |
| [Meeting bot](meeting-bot/) | Finds tasks, decisions and open questions in a meeting transcript | Minutes, a task list with owners and dates, and a calendar file |
| [Booking bot](booking-bot/) | Books, moves and cancels appointments in a Telegram chat | Confirmed appointments, reminders and an up-to-date calendar |
| [Code review bot](review-bot/) | Reads pull requests on GitHub and tries to disprove its own findings | Comments on the exact line, with a fix when there is one |
| [Phone bot](phone-bot/) | Answers the phone, takes messages and spots urgent calls | Messages with a number the caller confirmed, and urgent callers connected to a person |

Each bot has a product brief with the problem, the users, the decisions and their price, and the measures of success: [support](support-bot/PRODUCT_BRIEF.md), [invoice](invoice-bot/PRODUCT_BRIEF.md), [lead](lead-bot/PRODUCT_BRIEF.md), [meeting](meeting-bot/PRODUCT_BRIEF.md), [booking](booking-bot/PRODUCT_BRIEF.md), [code review](review-bot/PRODUCT_BRIEF.md) and [phone](phone-bot/PRODUCT_BRIEF.md).

## One place to manage them

The [control center](control-center/) runs all the bots from one page. It collects everything that needs a person, restarts bots that crash, keeps the API key in one place and enforces a monthly budget. [Any bot can be connected](control-center/CONNECTING.md) with a small file and a status command.

[![Claude turns a meeting into tasks, items from all bots wait in one list, and an invoice is accepted with one click](control-center/demo.gif)](control-center/)

## Measured with Claude

Each bot was run on labelled examples written to be difficult, once in its offline mode and once with Claude Opus 5.6. The examples are invented and the sets are small, so these numbers show the difference between the modes, not what to expect in your business. Each README lists the misses.

| Bot | What was counted | Offline mode | With Claude |
|---|---|---|---|
| [Support bot](support-bot/#test-results) | Questions answered from the right section | 9 of 28 | **27 of 28** |
| [Invoice bot](invoice-bot/#test-results) | Values read from unfamiliar layouts | 18 of 36 | **36 of 36** |
| [Lead bot](lead-bot/#test-results) | Leads with the right priority | 7 of 15 | **13 of 15** |
| [Meeting bot](meeting-bot/#test-results) | Tasks found in natural speech | 2 of 10 | **10 of 10** |
| [Booking bot](booking-bot/#test-results) | Requests understood in every detail | 12 of 20 | **15 of 20** |
| [Code review bot](review-bot/#test-results) | Planted problems found | 4 of 9 | **9 of 9** |
| [Phone bot](phone-bot/#test-results) | Calls handled correctly | 11 of 15 | **14 of 15** |

## What they have in common

- **AI reads, code decides.** Claude handles language. Sums, scores, dates and permissions are ordinary code that can be read and tested.
- **Claims need evidence.** Answers, budgets and tasks must quote their source, and code looks the quote up before anyone sees the result.
- **People stay in charge.** Uncertain cases go to a person. No bot pays, books or emails anything without a person's yes.
- **They run without an API key.** Each bot has a simpler offline mode, so you can try them all for free.
- **Honest numbers.** Every README shows measured results, including the bad ones, and says what has not been tested yet.

## Demos

The control center above runs with Claude. The demos below show the offline mode. All data is invented.

### Support bot

[![A customer gets sourced answers, then a question goes to the support team](support-bot/demo.gif)](support-bot/)

### Invoice bot

[![Sample invoices are read and marked as Ready, Review or Stop](invoice-bot/demo.gif)](invoice-bot/)

### Lead bot

[![Leads arrive in an inbox, sorted by priority](lead-bot/demo.gif)](lead-bot/)

### Meeting bot

[![Sentences in a transcript become tasks with owners and dates](meeting-bot/demo.gif)](meeting-bot/)

### Booking bot

[![A customer books a haircut, moves it and gets a reminder](booking-bot/demo.gif)](booking-bot/)

### Code review bot

[![Four problems in a change get a comment under the line that causes them](review-bot/demo.gif)](review-bot/)

### Phone bot

[![A caller leaves a message, and a caller with a leak is connected to a person](phone-bot/demo.gif)](phone-bot/)

## Built with

Python, the [Claude API](https://platform.claude.com/docs) with structured outputs, SQLite, FastAPI, python-telegram-bot and Twilio. The bots were designed, written and tested together with [Claude Code](https://claude.com/claude-code), one at a time: research, build, test, document, publish.

## License

[MIT](LICENSE)
