# ASX200 Radar

Explainable screener for ASX 200 stocks, built to surface names with a plausible path to a 15%+ total return over 6–12 months and to send one alert after the cash session closes.

**Stage 1 of 9 is in place:** configuration, the SQLite schema, and a cached data provider. Scoring, signals, the backtest, alerts, and the dashboard are not built yet.

General information only, not financial advice. Past performance does not guarantee future results. Consider your own circumstances or speak to a licensed adviser.

## Setup

Install Python 3.11 or newer and tick "Add python.exe to PATH". This PC did not have a standalone Python install; the checked-in workflow assumes a normal one, not an application that happens to ship Python.

From this folder, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
copy .env.example .env
python -m radar init-db
python -m radar check
python -m pytest
```

`python -m radar check` prints the database path, the latest completed ASX session, and each regime's threshold. It does not download prices.

A single-ticker download, once you want to confirm Yahoo is reachable:

```powershell
python -m radar fetch BHP.AX --start 2024-01-01
python -m radar fetch ^AXJO --start 2024-01-01
```

The second run of the same command should come from the SQLite cache rather than a fresh download of finished history.

## How the daily run will be scheduled

The job will be `python -m radar run`, started by Windows Task Scheduler at about 4:30pm Australia/Sydney, with **Start in** set to this folder. The OS clock already follows Sydney daylight saving when the PC timezone does. The scheduler command itself is added in a later stage. `radar run` does not exist yet.

Do not put passwords in `config.yaml`. SMTP and Telegram values stay in `.env`. Leaving `SMTP_HOST` blank turns email off.

## Layout

```
config.yaml              thresholds, regime weights, alert caps
.env.example             secrets template
radar/
  __main__.py            check, init-db, fetch
  config.py              typed settings
  calendar.py            last completed ASX session
  db.py                  SQLite models
  data/
    provider.py          DataProvider + cache rules
    yfinance_provider.py Yahoo source (swap this later)
    cache.py             price and fundamental storage
    normalize.py         Yahoo field units -> decimals
dashboard/               later
tests/
data/asx200.csv          later — constituent list
```

Later stages add `radar/factors/`, `regime.py`, `scoring.py`, `signals.py`, `backtest.py`, `notifiers/`, and `scheduler.py`.

## Decisions already made

- **Composite (when scoring is added):** `sum(weight × factor score) − risk penalty`, clamped to 0–100. Factor scores are 0–100. Weights for Risk-On, Neutral, and Risk-Off are in `config.yaml` and each set sums to 1.
- **Confidence labels are not assigned in config.** `confidence.high_min_hit_rate` only names a hit rate once a backtest has measured it. Until then a signal stays uncalibrated.
- **Cash dividend yield only.** Franking is not in the v1 income factor.
- **Look-ahead rule.** A fundamentals snapshot is stamped with the market date it was fetched. A request for an earlier date cannot see it, and it will not trigger a live download. An empty, low-confidence snapshot is returned instead. Yahoo's current quote is about today; using it for 2021 would bake today's ROE into the backtest.
- **Finished price history is cached.** A window that ends more than `history_is_final_after_days` before the current session is not downloaded again. Recent windows refresh after `price_ttl_hours`.
- **Point-in-time constituents are not available from Yahoo.** The backtest will have to use the current ASX 200 list. That survivorship bias will be stated with the results, not adjusted away.
- **Holidays.** Weekends are skipped. ASX public holidays are not. Add closure dates under `market.holidays` if you want them skipped when choosing the last completed session.
- **Snapshot confidence.** `full` / `partial` / `low` describes how many of the usual Yahoo fields arrived (ROE, margin, debt/equity, revenue growth, forward P/E, dividend yield, target price). A missing interest cover does not by itself mark the whole snapshot low, because Yahoo often omits it. Factor code will still neutral-score the specific input it does not have.

## Data provider

Anything that needs prices or fundamentals should depend on `DataProvider`, not on yfinance. `build_provider()` in `radar/data/factory.py` is the only place that constructs the Yahoo client. A later paid source implements `fetch_prices` and `fetch_fundamentals_raw` and can keep this cache.

Price frames are indexed by session date and always have `open`, `high`, `low`, `close`, `adj_close`, and `volume`.

## Tests

```powershell
python -m pytest
```

The tests do not call Yahoo. They use an in-process fake source and a temporary database.
