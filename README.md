# CS2 Market Intelligence Bot

An asynchronous Python bot that scans **CSFloat** for underpriced CS2 skins, music kits, and stickers. Instead of trusting CSFloat's stale AI "deal %," it computes its **own fair value** from live cross-platform data, scores each opportunity **0–100**, and either bids/buys automatically or logs in a safe **dry-run** mode.

> Educational / personal project. Runs in dry-run by default — no real purchases unless explicitly enabled.

## Highlights
- **Independent pricing engine** — fair value = equal-weighted blend of CSFloat float-adjusted reference, Skinport bulk median (cached, refreshed every 5 min), and DMarket minimum (fetched on-demand only for flagged listings).
- **0–100 opportunity scoring** — 60% discount below fair value, 20% float quality within wear tier, 20% market liquidity.
- **Fee-aware sell advisor** — computes fee-adjusted net across CSFloat / Skinport / DMarket to flag genuine cross-market arbitrage.
- **Risk controls** — per-item bid cap, max-bid fraction of fair value, total budget ceiling, and bid cooldowns.
- **Async I/O** — concurrent API calls with rate-limit handling via `aiohttp`.
- **Discord alerts** — webhook embeds for deals and arbitrage.

## Architecture
| File | Responsibility |
|---|---|
| `main.py` | Entry point, logging, config validation |
| `bot.py` | Scan loop — poll, evaluate, execute |
| `pricing.py` | Cross-platform price engine (Skinport cache + DMarket on-demand) |
| `strategy.py` | 0–100 scoring algorithm and hard filters |
| `sell_advisor.py` | Fee-adjusted sell + arbitrage detection |
| `csfloat.py` | CSFloat API client (listings, bid, purchase) |
| `models.py` | Typed dataclasses (Listing, PriceData, Deal, …) |
| `state.py` | Persistent budget tracking |
| `notifier.py` | Discord webhook alerts |
| `config.py` | All tunable parameters |

## Tech
Python 3.10 · asyncio · aiohttp · python-dotenv

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env      # add your CSFLOAT_API_KEY + DISCORD_WEBHOOK_URL
python main.py            # dry-run by default
```
To enable live execution, set `DRY_RUN=false` in `.env`.

## Disclaimer
Personal project for learning async systems and market-data modeling. Use at your own risk and in line with each platform's Terms of Service.
