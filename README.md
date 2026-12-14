# Valtrix - **Your market, one clear view.**

Track competitor prices. Understand market movements. Protect your profit.

Valtrix helps Pakistani sellers decide when to change a price. It uses Olostep to find comparable listings and collect product pages, stores verified observations in SQLite, and shows what a competitor's move means for your margin. You approve the listings and decide whether to act.

[Workflow](#how-valtrix-works) · [Dashboard preview](#dashboard-preview) · [Prerequisites](#prerequisites) · [Quick start](#quick-start) · [Configuration](#configuration) · [Seller workflow](#seller-workflow)

[Olostep integration](#olostep-integration) · [Pricing](#pricing-decisions) · [Alerts](#alerts-and-scheduling) · [Project map](#project-map) · [Tests](#verification) · [Troubleshooting](#troubleshooting) · [License](#license)

## Project Status

Valtrix runs locally in a single shared workspace. The main dashboard uses saved seller data. A separate replay app provides an isolated walkthrough. The repository includes a Windows launcher and automated tests. Public multi-user deployment, access controls and production readiness have not been established.

| Seller question | Where to look |
| --- | --- |
| Which offers are comparable? | Review product variants and approve individual listings before tracking. |
| Who changed their price? | Filter history by seller and date, or inspect the watchlist for recent moves. |
| Can I afford to match the market? | Compare the lowest confirmed in-stock offer with your minimum selling price. |

## How Valtrix Works

**Discovery** establishes which listings to trust. **Monitoring** revisits those listings when you request a check or run the optional scheduler. Each monitoring pass can update history even when no alert is due.

```mermaid
flowchart TD
    subgraph Discover["1 · Discover and approve"]
        A["Open the Streamlit dashboard"] --> B["Add URL, title, selling price and margin goal. Cost is optional."]
        B --> C["Request Olostep Search and filter candidate links"]
        C --> D["Collect and parse each eligible product page"]
        D --> E{"Valid listing, matching variant and eligible PKR price?"}
        E -->|No| X["Exclude from tracking"]
        E -->|Yes| F{"Seller approves this competitor?"}
        F -->|No| X
        F -->|Yes| G["Save tracked listing and initial price in SQLite"]
    end

    subgraph Monitor["2 · Check active listings"]
        G --> H["Run Check now or an enabled daily check"]
        H --> I{"Cached page entry?"}
        I -->|No| J["Fetch via Olostep Scrape or Batch"]
        I -->|Yes| K["Extract price and stock"]
        J --> K
        K --> L{"Usable PKR price for this listing?"}
        L -->|No| S["Log skipped check"]
        L -->|Yes| M{"In stock?"}
        M -->|No| S
        M -->|Yes or unknown| N["Compare with previous price and timestamp"]
        N -->|Stale, duplicate or implausible| S
        N -->|Valid| P["Store observation in SQLite"]
    end

    subgraph Decide["3 · Review changes and notify"]
        P --> Q{"Price movement?"}
        Q -->|Baseline or unchanged| U["Dashboard and watchlist on next load"]
        Q -->|Rise or smaller drop| V["Record change"]
        Q -->|Drop meets threshold| R{"Seller cost, margin and confirmed stock available?"}
        R -->|Yes| T["Calculate margin floor and suggest a price locally"]
        R -->|No| W["Leave suggestion pending or inapplicable"]
        T --> Y{"New drop alert for this listing and price?"}
        W --> Y
        Y -->|No| U
        Y -->|Yes| V
        V --> U
        V --> Z{"Telegram enabled and message accepted?"}
        Z -->|No| AA["Try email if configured"]
        Z -->|Yes| AB["Save delivery status"]
        AA --> AB
        AB --> U
        S --> U
    end
```

**The seller makes the final decision.** Applying a suggestion updates the local selling price only. Valtrix has no marketplace publishing step. An unknown stock status can enter history, but the pricing calculation needs at least one confirmed in-stock offer for the product.

## Dashboard Preview

No application screenshots are included yet. The paths below are suggested locations for future captures. Use the main dashboard and obscure private business information before sharing.

| View | Suggested file | What to capture |
| --- | --- | --- |
| Main dashboard and price radar | `docs/screenshots/price-radar.png` | Selected product, current price and market low |
| Competitor comparison | `docs/screenshots/competitor-comparison.png` | Price chart, date range, seller prices and stock |
| Watchlist and alerts | `docs/screenshots/watchlist-alerts.png` | A recorded change and its notification outcome |
| Pricing recommendation | `docs/screenshots/pricing-recommendation.png` | A recommendation with its reason and estimated margin |

## Prerequisites

- **Runtime** — Python 3.12.5 was tested on Windows. Use Python 3.12 with `venv` and `pip` to reproduce this setup. The project does not declare a minimum Python version.
- **Platform** — The launcher and PowerShell examples target Windows. [daily.py](daily.py) also implements POSIX locking. The macOS and Linux commands below are provided for convenience and have not been verified on those systems.
- **Network** — Dependency installation needs a package source. Live discovery and collection require outbound HTTPS and an Olostep key. Reading saved prices requires no Olostep requests. The main dashboard references Google Fonts for typography.
- **Optional services** — Claude and Telegram require their own credentials and HTTPS connectivity. Email requires access to an SMTP server on port 587. Local pricing and dashboard alerts work without these services.
- **JavaScript tests only** — Node.js 24.22.3 was used for the range test. Running the Streamlit app needs no Node.js build step.

## Technology Stack

| Layer | Technology | Role |
| --- | --- | --- |
| Application | Python, Streamlit, JavaScript and CSS | Python serves the workspace. A custom browser component renders interactive views. |
| Data | SQLite and local files | Store product history, review files, settings, cached pages and usage estimates. |
| Collection | Olostep Python SDK | Search for offers and retrieve individual or batched product pages. |
| Pricing | Python `Decimal` and optional Anthropic SDK | Compute whole-PKR decisions and optionally explain them. |
| Notifications | Telegram Bot API via Requests, SMTP via `smtplib` | Send alerts and record provider acceptance. |
| Scheduling | APScheduler, `zoneinfo` and `tzdata` | Run optional daily checks in Pakistan time. |

See [requirements.txt](requirements.txt) for runtime version constraints and [Verification](#verification) for the extra SMTP test packages. Optional integrations can remain disabled even when their SDKs are installed.

## Quick start

Open the project folder in VS Code. For a fresh Windows setup, use Python 3.12 and a PowerShell terminal. If the Windows Python launcher (`py`) is unavailable, use `python -m venv venv` after confirming `python --version` reports Python 3.12.

```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open the local URL printed by Streamlit, usually [localhost:8501](http://127.0.0.1:8501). For future launches on Windows, double-click [Start-Dashboard.cmd](Start-Dashboard.cmd). On macOS or Linux, create the environment with `python3 -m venv venv` and substitute `./venv/bin/python` for the Windows interpreter path.

The main app reads `price_monitor.db`. A fresh installation starts empty. Opening the dashboard or reloading saved data uses no Olostep credits. Live searches and checks can consume credits. A monitoring check can also trigger configured notifications.

### Configuration

Edit the local `.env` using [.env.example](.env.example) as a guide. Restart running processes after changes. Keep secrets out of screenshots, logs and source archives.

| Setting | Purpose |
| --- | --- |
| `OLOSTEP_API_KEY` | Required for live collection and competitor discovery. Obtain a key from the [Olostep dashboard](https://www.olostep.com/dashboard/). |
| `OLOSTEP_API_TIMEOUT` | SDK timeout in seconds. The project default is 60. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Optional Claude explanations for pricing decisions. Local rules work independently. |
| `TELEGRAM_ENABLED`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Primary alert channel. Start a private chat with your bot and use the recipient chat ID. |
| `SMTP_ENABLED`, `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TO` | Email fallback with STARTTLS on port 587 and one recipient. Use an app password if required by the provider. |
| `MONITOR_TIME` | Daily time in 24-hour Pakistan time. Defaults to `09:00` until a time is saved in Settings. Scheduling requires a separate process. |

Set each desired notification switch to `true`. Both default to `false` in the example file.

## Seller workflow

1. **Add your product.** Enter an HTTPS product page from Daraz, OLX Pakistan or Zellbury, a short title, selling price in PKR and minimum gross margin. Include model, capacity or pack size in the title. You can add cost later.
2. **Choose your competitors.** Review the search results, open the links and approve only comparable variants. Check condition, seller identity, bundle contents and availability. A new approval replaces the active list for that product and retains earlier price history.
3. **Monitor market prices.** Select a product on the radar or use Ctrl+K / Cmd+K. Confirm **Check now** to check that product. The first valid price establishes a baseline.
4. **Turn price changes into action.** Open **Watchlist & alerts** for changes and skipped checks. Review the suggested price, apply it locally or ignore it. Valtrix never publishes a price to a marketplace.

**Dashboard** shows the last observed price per seller per day over 7, 14, 30 or 90 calendar days ending today in Pakistan. The coverage label shows how many days contain data. The dashed line marks your current price or a direct watch's starting price. **History** preserves individual observations and exports filtered CSV data.

A direct watch compares a listing with its own starting price. The database supports these records separately from the seller onboarding form. Pause or resume monitoring from the watchlist. Restore removed products from Settings.

## Olostep integration

Olostep supplies search results and page content. Valtrix handles matching, price validation, storage, decisions and notifications in Python.

```mermaid
flowchart TD
    A["Seller listing and search terms"] --> B{"Search cached?"}
    B -->|No| C["Olostep Search"]
    C --> D["Filter titles, variants and listing IDs"]
    B -->|Yes| D
    D --> E["Check candidate pages via cache or Olostep Scrape"]
    E --> F["Verify price, stock and variant"]
    F --> G{"Seller approves?"}
    G -->|Yes| H["Tracked listings in SQLite"]
    G -->|No| X["Leave untracked"]
    H --> I["Deduplicate URLs at check time"]
    I --> J{"Page cached?"}
    J -->|No| K{"Uncached group size?"}
    K -->|1 to 4| L["Olostep Scrape"]
    K -->|5 to 100| M["Olostep Batch and retrieve by custom ID"]
    J -->|Yes| N["Local extraction and validation"]
    L --> N
    M --> N
    N --> O["Compare with SQLite history and log outcome"]
    O --> P["Dashboard and history"]
    O -->|Price changed| Q["Alert rules and eligible margin reviews"]
    Q -->|Eligible notification| R["Telegram with email fallback"]
```

| Capability | How Valtrix uses it | Implementation |
| --- | --- | --- |
| Search | `client.searches.create` requests up to 12 results across `daraz.pk`, `olx.com.pk` and `zellbury.com`. Search results are candidates for review. | [search.py](tools/search.py), [finder.py](tools/finder.py) |
| Scrape | `client.scrapes.create` requests HTML and Markdown together. Single-page waits are 5 seconds for Daraz and OLX and 6 seconds for Samsung. | [pages.py](tools/pages.py) |
| Batch | After deduplication and cache lookup, groups of 5–100 pending URLs use `client.batches.create`. Smaller groups use individual scrapes. Custom IDs associate out-of-order results with the right URLs. | [batch.py](tools/batch.py) |
| Structured extraction | The optional `--llm` experiment requests JSON with `title`, `price`, `currency` and `in_stock`. Routine monitoring uses local parsing. | [spike_test.py](spike_test.py), [pages.py](tools/pages.py) |
| Cache and accounting | A 10-minute disk cache limits repeated calls. The project checks its estimated budget before live requests and logs usage in `credit_log.csv`. | [cache.py](tools/cache.py), [credits.py](credits.py) |

The search cache key includes the query, domains and result limit. Page caching uses the URL. A cached failure can also prevent an immediate retry. The individual page waits listed above apply to single-page requests. Batch jobs supply a custom ID and URL for each item.

Batch processing keeps completed results if other items fail. It avoids immediately scraping failed items again. This limits duplicate charges when only part of a batch succeeds.

### What the project actually ran

This development snapshot comes from `credit_log.csv` and includes the optional extraction experiments. The log stays local and is excluded from source control. The dashboard calculates ongoing usage from the local log.

| Operation | Recorded result | Estimated credits |
| --- | --- | ---: |
| Search | 1 successful search | 15 |
| Single-page collection | 17 successful scrapes | 17 |
| Batch | 1 batch with 5 retrieved pages | 5 |
| Structured extraction | 3 successes and 3 failed attempts | 30 |
| **Total** | **Local estimate** | **67** |

The default local budget is 5,000 estimated credits. One fresh discovery can use about 20 credits for a search plus five page checks. A later check of two uncached competitors costs about two estimated credits. Use the provider dashboard to reconcile actual billing.

**Daraz example.** During development a 13-piece makeup brush set listed at Rs. 280 was matched with two seller-approved listings observed at Rs. 315 and Rs. 313. The gap to the lower competitor was Rs. 33. These historical prices illustrate the approval workflow and are never seeded into a fresh dashboard.

### How listings are checked

[Matching rules](tools/matching.py) reject the seller's own listing, duplicate IDs and incompatible variants during discovery. They check relevant brand, model, condition, PTA status, storage and pack count. At least 60% of the significant title keywords must match. Up to five candidates receive page checks. The default discovery price band is 50%–150% of the seller's price.

[Product extraction](tools/scraper.py) and [PKR parsing](tools/price_parser.py) handle different page conventions.

- **Daraz** uses a dedicated product extractor. The finder also reads seller and brand details from Markdown when available.
- **OLX Pakistan** excludes related ads and prefers precise metadata when a displayed lakh or crore amount is rounded. Review estimates and condition manually.
- **Zellbury and compatible storefronts** use price metadata or JSON-LD product offers. The generic parser assumes PKR if currency metadata is missing. Check the storefront currency before relying on that value. A store changing its markup can interrupt extraction.
- **KK Mart** uses the generic price parser. If stock is unknown, a matching “In stock” line with the product title in Markdown can confirm availability.
- **Samsung Pakistan** has a specific rule for the Galaxy S26 Ultra 256 GB full purchase price. Ambiguous offers are skipped. This rule does not cover every Samsung model.

Discovery is limited to the three search domains. Additional parser rules for direct watches do not expand the seller form’s accepted domains.

The monitor skips missing or nonpositive prices, mismatched URLs, non-PKR results, known stockouts, stale observations and moves greater than 60% in either direction. Unknown stock can appear in history. Only confirmed in-stock prices inform a recommendation.

## Pricing decisions

During a monitoring run, a drop of **3% or more** from the previous observation triggers a pricing review by default. Change the threshold in Settings. A review uses the lowest eligible competitor price, the seller's current price, unit cost and target margin.

The monitor makes one decision per qualifying product using eligible observations from that check. The dashboard can also calculate a suggestion from the latest saved in-stock prices whenever you open a product. Check each seller’s timestamp before applying it.

| Situation | Local pricing decision |
| --- | --- |
| The market low falls below your floor | Protect the margin by suggesting the floor. |
| Your price is between the floor and the market low, inclusive | Hold the current price. |
| Your price is below the floor but the market low is at or above it | Restore the price to the floor. |
| Your price is above a viable market low | Calculate a competitive whole-rupee price while respecting the floor. |

```text
Gross margin (%) = 100 × (selling price − unit cost) / selling price
Minimum selling price = max(1, ceil(unit cost / (1 − margin percentage / 100)))
Maximum unit cost = floor(selling price × (1 − margin percentage / 100))
```

The floor uses whole PKR, a nonnegative cost and a target margin from 0% up to, but excluding, 100%. At Rs. 280 with a 20% minimum margin, the highest compatible cost is Rs. 224. That limit cannot establish the supplier's actual cost. Until the seller provides cost and margin, Valtrix can record price movements and leaves the recommendation pending.

[pricing.py](pricing.py) calculates the price using local rules and whole-rupee rounding. Optional Claude integration explains a fixed decision in Roman Urdu for alerts. If the service is unavailable, the local explanation remains available.

## Alerts and scheduling

A baseline or unchanged price creates no price-change message. For a new move, the monitor records the event locally, tries Telegram and falls back to email if Telegram is unavailable or unconfirmed. The drop threshold controls pricing review. Increases and smaller drops can still generate alerts. Qualifying drop alerts are deduplicated by competitor ID and price, even across restarts. A repeated drop to the same amount can appear in history without a second message. Provider acceptance does not prove inbox delivery.

Daily checks are **off by default**. The preview command shows the next scheduled time without collecting prices. The scheduler reads the saved SQLite rule at startup and falls back to `MONITOR_TIME` if no rule exists. Restart the scheduler after changing its time. Saving rules in Settings never starts it.

```powershell
.\venv\Scripts\python.exe monitor.py --next-run
```

Run the following commands separately only when you intend to check live listings. They may use credits and send notifications.

```powershell
# Check all active products once
.\venv\Scripts\python.exe monitor.py --once

# Start a dedicated scheduler process
.\venv\Scripts\python.exe monitor.py --schedule
```

Keep the scheduler process running and the machine awake. Ctrl+C stops it. [daily.py](daily.py) uses APScheduler, the `Asia/Karachi` time zone, a cross-process lock and rotating logs.

## Project map

| Files | Responsibility |
| --- | --- |
| [dashboard.py](dashboard.py), [dashboard_forms.py](dashboard_forms.py) | Streamlit entry point, SQLite snapshots, forms and confirmed actions |
| [dashboard.js](dashboard.js), [dashboard.css](dashboard.css) | Interactive radar, charts, filters, watchlist, themes and CSV export |
| [monitor.py](monitor.py), [pricing.py](pricing.py) | Observation validation, comparisons, thresholds and margin decisions |
| [tools/](tools/) | Olostep integration, matching, extraction and caching |
| [db.py](db.py) | SQLite schema, transactions, approvals, price history and alert records |
| [notifier.py](notifier.py), [daily.py](daily.py) | Telegram, SMTP fallback and optional daily checks |
| [config.py](config.py), [credits.py](credits.py) | Settings, site waits, timeouts, cache paths and estimated usage |
| [replay.py](replay.py), [demo.py](demo.py) | Isolated synthetic replay for development |
| [tests/](tests/) | Python and JavaScript regression tests |

### Data and privacy

SQLite stores products, competitors, prices, direct watches, alert records, check logs, workspace state and rules. Timestamps are stored in UTC and displayed in Pakistan time. Back up `price_monitor.db` with the app and scheduler stopped before moving installations.

Keep `.env`, databases, `competitor_lists/`, `.cache/`, `.debug/`, `spike_output/`, `credit_log.csv` and `monitor.log` private. These can contain credentials, commercial data, raw pages or URLs. Only collect listings you have permission to monitor. The local dashboard shares one workspace. Add authentication and isolate user data before offering public access.

## Verification

Run the offline suite from the repository root. Install the dependencies first. Without `aiosmtpd` and `trustme`, pytest skips the [local SMTP integration test](tests/test_local_email.py). The JavaScript test requires Node.js and uses its built-in test runner.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt "aiosmtpd>=1.4.6,<2" "trustme>=1.2,<2"
.\venv\Scripts\python.exe -m pytest -q tests
node --test tests/test_ranges.mjs
```

The suite covers price parsing, discovery, SQLite, duplicate protection, pricing, monitoring, scheduling, notification fallback and date boundaries. External provider calls are simulated. The SMTP integration test uses a local TLS server and temporary inbox. The Node.js test exercises the dashboard component with a simulated browser environment, including Pakistan midnight boundaries and the 7, 14, 30 and 90-day ranges.

For an isolated walkthrough, run `.\venv\Scripts\python.exe -m streamlit run replay.py`. Replay uses temporary synthetic observations and does not send notifications or consume Olostep credits.

### Developer diagnostics

Check the configured Telegram bot, chat and SMTP login without sending a message.

```powershell
.\venv\Scripts\python.exe notifier.py --verify
```

Each of the next commands sends **one real connection message** to its configured destination. These actions are excluded from the website.

```powershell
.\venv\Scripts\python.exe notifier.py --test telegram
.\venv\Scripts\python.exe notifier.py --test email
```

For a live extraction investigation, replace the placeholder with a permitted URL. These commands use Olostep credits. Use `--force` only when a fresh response is worth the extra cost.

```powershell
$url = "YOUR_PERMITTED_PRODUCT_URL"
.\venv\Scripts\python.exe spike_test.py $url
.\venv\Scripts\python.exe spike_test.py $url --llm --force
```

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Fresh dashboard is empty | Add a product and approve matches. A source-only installation has no seller history. |
| The 7-day and 14-day charts show the same prices | Read the coverage label. Both periods may contain the same observations. Use History for individual timestamps. |
| Check now returns the same observation | The cached page may still be valid. Wait ten minutes before expecting a fresh fetch. |
| A listing disappears from the comparison | Review skipped checks, stock status, currency, variant and page markup. |
| Telegram times out | Check network access to `api.telegram.org`, start the bot and verify the private chat ID. Run the [connection check](#developer-diagnostics) after restarting. |
| Email is missing | Check the email switch, STARTTLS login, sender, recipient and spam folder. A successful Telegram send normally skips email. |
| A scheduled check never runs | Check the time saved in Settings, confirm the scheduler process is active and inspect `monitor.log`. Opening the dashboard alone leaves scheduling off. |

