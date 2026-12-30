# Day Trading: how-to guide

Live site: https://sraza007.github.io/dt/

Each row is one chart, with the reasons for its moves beside it. Pick **1D, 1W, 1M, 3M, 1Y, 5Y or All** at the top and every chart and its reasons change together.

![One-week view](docs/one-week.jpg)

## Reading a chart

- **Numbers on the line** mark the sharpest moves in that range. The same numbers on the right give the date, the size of the move and what was reported.
- **Dashed line:** the starting price for that range.
- **High and Low** under the chart are the highest and lowest prices traded in the range you picked, and when. They can sit slightly outside the line, which is drawn from closing prices.
- **"The Nasdaq 100 also fell…"** means the whole market moved that way, so it wasn't only this stock. Crypto is compared with Bitcoin.
- **"No clear reason found"** means no headline passed the filter. Sometimes there isn't a known reason.
- **1D** shows today's news and the sharpest half hour of the day.
- **All** uses a scale where equal percentage moves look equal, so the early years aren't a flat line.
- Move your mouse over a chart to see the price at any point.

![One-day view](docs/one-day.jpg)

## Put it on GitHub (about 10 minutes)

1. Create a new **public** repository, for example `dt`. Leave "Add a README" unticked.
2. Go to **Settings → Pages** and set **Source** to **GitHub Actions**. Do this before uploading.
3. Click **uploading an existing file**, unzip the download and drag in everything inside the folder, including `.github`. Commit.
4. Open the **Actions** tab and watch **Update and publish**. The first run takes about 10 minutes.
5. Your site is at `https://<your-username>.github.io/dt/`.
6. In **Settings → Environments**, add `wait-short` with a 10-minute wait timer and `wait-long` with a 45-minute one. These set how often it updates. Without them it updates nonstop.

Prices show up after the first run. Headlines fill in over several runs, newest moves first, because Google News limits how fast they can be looked up. To speed it up, use **Actions → Update and publish → Run workflow**.

## Add or remove a chart

Edit `assets.json`. Copy a line and change it:

| Field | What it is |
|---|---|
| `name`, `ticker` | What's shown on the card |
| `group` | Which section of the dropdown it's in |
| `kind` | `stock`, `crypto` or `metal` |
| `yahoo` | Symbol on Yahoo Finance (Canadian stocks end in `.TO`) |
| `tradingview` | Symbol for the live chart link |
| `search` | What to search Google News for |
| `mentions` | Names a headline has to include |

## Know the limits

- **Prices are delayed.** Each update books the next one: about every 15 to 20 minutes on weekdays from an hour before the US market opens until it closes (7:30 am to 3:00 pm Alberta time in winter, 6:30 am to 2:00 pm in summer), and about hourly the rest of the time. For fresh prices sooner, use **Actions → Update and publish → Run workflow** (about 10 minutes). The page turns the "updated" note yellow after 3 hours. Use the live chart link before acting on anything.
- **Reasons are matched automatically** from headlines. They're a likely explanation, not proof.
- News from before 2006 isn't searched.
- GitHub pauses scheduled updates after 60 days with no commits. Re-enable them on the Actions tab.
- Yahoo Finance and Google News are used without an official agreement, so either could change or stop working.
- Information only, not financial advice.
- To stop the updates: **Actions → Update and publish → ••• → Disable workflow**, then cancel any run still waiting.
