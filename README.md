# Valtrix

**Your market, one clear view.**

Track competitor prices. Understand market movements. Protect your profit.

Valtrix helps Pakistani sellers decide when to change a price. It uses Olostep to find comparable listings and collect product pages, stores verified observations in SQLite, and shows what a competitor's move means for your margin. You approve the listings and decide whether to act.

[Quick start](#quick-start) · [Seller workflow](#seller-workflow) · [Olostep integration](#olostep-integration) · [Pricing](#pricing-decisions) · [Alerts](#alerts-and-scheduling) · [Tests](#verification) · [Troubleshooting](#troubleshooting)

## Quick start

Open the project folder in VS Code. For a fresh Windows setup, use Python 3.12 and a PowerShell terminal.

```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open the local URL printed by Streamlit, usually [localhost:8501](http://127.0.0.1:8501). For future launches on Windows, double-click [Start-Dashboard.cmd](Start-Dashboard.cmd). On macOS or Linux, create the environment with `python3 -m venv venv` and substitute `./venv/bin/python` for the Windows interpreter path.

The main app reads `price_monitor.db`. A fresh installation starts empty. Opening the dashboard or reloading saved data uses no Olostep credits. A live search or price check can consume credits and trigger configured notifications.

### Configuration

Edit the local `.env` using [.env.example](.env.example) as a guide. Restart running processes after changes. Keep secrets out of screenshots, logs and source archives.

| Setting | Purpose |
| --- | --- |
| `OLOSTEP_API_KEY` | Required for live collection and competitor discovery. Obtain a key from the [Olostep dashboard](https://www.olostep.com/dashboard/). |
| `OLOSTEP_API_TIMEOUT` | SDK timeout in seconds. The project default is 60. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Optional Claude explanations for pricing decisions. Local rules work independently. |
| `TELEGRAM_ENABLED`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Primary alert channel. Start a private chat with your bot and use the recipient chat ID. |
| `SMTP_ENABLED`, `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TO` | Email fallback with STARTTLS on port 587 and one recipient. Use an app password if required by the provider. |
| `MONITOR_TIME` | Daily time in 24-hour Pakistan time. Defaults to `09:00`. Scheduling requires a separate process. |

Set each desired notification switch to `true`. Both default to `false` in the example file.

## Seller workflow

1. **Add your product.** Enter an HTTPS product page from Daraz, OLX Pakistan or Zellbury, a short title, selling price in PKR and minimum gross margin. Include model, capacity or pack size in the title. You can add cost later.
2. **Choose your competitors.** Review the search results, open the links and approve only comparable variants. Check condition, seller identity, bundle contents and availability.
3. **Monitor market prices.** Select a product on the radar or use Ctrl+K / Cmd+K. Confirm **Check now** to check that product. The first valid price establishes a baseline.
4. **Turn price changes into action.** Open **Watchlist & alerts** for changes and skipped checks. Review the suggested price, apply it locally or ignore it. Valtrix never publishes a price to a marketplace.

**Dashboard** shows the last observed price per seller per day over 7, 14, 30 or 90 calendar days ending today in Pakistan. The coverage label shows how many days contain data. The dashed line marks your current price or a direct watch's starting price. **History** preserves individual observations and exports filtered CSV data.

A direct watch compares a listing with its own starting price. The database supports these records separately from the seller onboarding form. Pause or resume monitoring from the watchlist. Restore removed products from Settings.

## Olostep integration

Olostep supplies search results and page content. Valtrix handles matching, price validation, storage, decisions and notifications in Python.

```mermaid
flowchart TD
    A[Seller listing] --> B[Olostep Search]
    B --> C[Filter titles and listing IDs]
    C --> D[Olostep Scrape]
    D --> E[Verify price and variant]
    E --> F[Seller approval]
    F --> G[Tracked listings]
    G --> H{Cached page available?}
    H -->|Yes| J[Local extraction]
    H -->|No| I[Olostep Scrape or Batch]
    I --> J
    J --> K[Validate and compare]
    K --> L[(SQLite)]
    L --> M[Dashboard and history]
    K --> N[Price changes and margin review]
    N --> O[Telegram with email fallback]
```

| Capability | How Valtrix uses it | Implementation |
| --- | --- | --- |
| Search | `client.searches.create` requests up to 12 results across `daraz.pk`, `olx.com.pk` and `zellbury.com`. Search results are candidates for review. | [search.py](tools/search.py), [finder.py](tools/finder.py) |
| Scrape | `client.scrapes.create` requests HTML and Markdown together. Single-page waits are 5 seconds for Daraz and OLX and 6 seconds for Samsung. | [pages.py](tools/pages.py) |
| Batch | After deduplication and cache lookup, groups of 5–100 pending URLs use `client.batches.create`. Smaller groups use individual scrapes. Custom IDs associate out-of-order results with the right URLs. | [batch.py](tools/batch.py) |
| Structured extraction | The optional `--llm` experiment requests JSON with `title`, `price`, `currency` and `in_stock`. Routine monitoring uses local parsing. | [spike_test.py](spike_test.py), [pages.py](tools/pages.py) |
| Cache and accounting | A 10-minute disk cache limits repeated calls. The project checks its estimated budget before live requests and logs usage in `credit_log.csv`. | [cache.py](tools/cache.py), [credits.py](credits.py) |

Batch processing keeps completed results if other items fail. It avoids immediately scraping failed items again. This limits duplicate charges when only part of a batch succeeds.

### What the project actually ran

The development credit log recorded the following activity. Counts describe a past run history. The dashboard calculates ongoing usage from the local log.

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
- **Zellbury and compatible storefronts** use price metadata or JSON-LD product offers. A store changing its markup can interrupt extraction.
- **Samsung Pakistan** has a specific rule for the Galaxy S26 Ultra 256 GB full purchase price. Ambiguous offers are skipped. This rule does not cover every Samsung model.

The monitor skips missing or nonpositive prices, mismatched URLs, non-PKR results, known stockouts, stale observations and moves greater than 60% in either direction. Unknown stock can appear in history. Only confirmed in-stock prices inform a recommendation.

## Pricing decisions

A drop of **3% or more** from the previous observation triggers a pricing review by default. Change the threshold in Settings. A review uses the lowest eligible competitor price, the seller's current price, unit cost and target margin.

```text
Gross margin (%) = 100 × (selling price − unit cost) / selling price
Minimum selling price = ceil(unit cost / (1 − margin percentage / 100))
Maximum unit cost = floor(selling price × (1 − margin percentage / 100))
```

At Rs. 280 with a 20% minimum margin, the highest compatible cost is Rs. 224. That limit cannot establish the supplier's actual cost. Until the seller provides cost and margin, Valtrix can record price movements and leaves the recommendation pending.

[pricing.py](pricing.py) calculates the price using local rules and whole-rupee rounding. Optional Claude integration explains a fixed decision in Roman Urdu for alerts. If the service is unavailable, the local explanation remains available.

## Alerts and scheduling

A baseline or unchanged price creates no price-change message. For a new move, the monitor records the event locally, tries Telegram and falls back to email if Telegram is unavailable or unconfirmed. Qualifying drop alerts are deduplicated by competitor ID and price. Provider acceptance does not prove inbox delivery.

Daily checks are **off by default**. The preview command only shows the next scheduled time.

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

Run the offline suite from the repository root. The JavaScript test requires Node.js and uses its built-in test runner.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m pytest -q tests
node --test tests/test_ranges.mjs
```

The suite covers price parsing, discovery, SQLite, duplicate protection, pricing, monitoring, scheduling, notification fallback and date boundaries. External provider calls are simulated. The SMTP integration test uses a local TLS server and temporary inbox.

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
| Telegram times out | Check network access to `api.telegram.org`, start the bot and verify the private chat ID. Run `notifier.py --verify` after restarting. |
| Email is missing | Check the email switch, STARTTLS login, sender, recipient and spam folder. A successful Telegram send normally skips email. |
| A scheduled check never runs | Confirm the scheduler process is active and inspect `monitor.log`. Opening the dashboard alone leaves scheduling off. |

