# CS2 Market Intelligence Bot — Project Handoff

## What this is
A Python async bot that scans CSFloat for underpriced CS2 skins, music kits, and stickers. It computes its own fair value using live data from Skinport and DMarket (instead of trusting CSFloat's stale AI model), scores each opportunity 0–100, and either bids/buys automatically or logs in dry-run mode.

## File structure
```
cs2_sniper/
├── main.py          — entry point, logging setup, config validation
├── bot.py           — main scan loop (polls CSFloat, evaluates deals, executes)
├── models.py        — typed dataclasses: Listing, PriceData, Deal, SellAnalysis, BidRecord
├── config.py        — all tunable parameters (thresholds, fees, intervals, filters)
├── csfloat.py       — CSFloat API client (fetch listings, place bid, purchase)
├── pricing.py       — cross-platform price engine (Skinport bulk cache + DMarket on-demand)
├── strategy.py      — deal scoring algorithm (0–100) and hard filters
├── sell_advisor.py  — fee-adjusted sell calculator + cross-market arbitrage detection
├── state.py         — persistent budget tracking (state.json survives restarts)
├── notifier.py      — Discord webhook embeds (deal alerts + arbitrage alerts)
├── .env             — API keys (never commit this)
└── requirements.txt — aiohttp, python-dotenv, brotli
```

## How it works

### Price engine
CSFloat's "deal %" is computed at listing time using a stale AI model and is NOT updated when prices change. The bot ignores it entirely and computes its own fair value:
- `predicted_price` from CSFloat reference (float-adjusted, embedded in every listing — free)
- `median_price` from Skinport bulk cache (refreshed every 5 min, free, no auth needed)
- `min_price` from DMarket (on-demand per flagged listing only)
- Fair value = equal-weighted average of available sources

### Scoring (0–100)
- **60 pts** — discount % below fair value (caps at 40% for full score)
- **20 pts** — float position quality within wear tier (lower float = higher score)
- **20 pts** — liquidity (CSFloat ref_quantity + Skinport quantity)

### Filters
- Weapons: Pink (Classified) + Red (Covert), Factory New + Minimal Wear only, no knives
- Music kits and stickers: included, bypass rarity/wear filters
- Min liquidity: 5 items listed across platforms
- Min deal threshold: 15% below fair value
- Min opportunity score: 40/100

### Execution
- Auctions: `POST /v1/listings/{id}/bid` with price in cents
- Buy-now: `POST /v1/listings/{id}/buy` (verify endpoint in CSFloat docs before going live)
- Cooldown: 60 seconds between any two executions
- Budget cap: $100 total, persisted in `state.json`
- Warning logged when within $20 of cap

### Sell advisor
`sell_advisor.py` has two functions:
- `analyse_sell(name, float_val, fair_value, target_price)` — returns net proceeds on CSFloat (2%), Skinport (12%), DMarket (5%) after fees
- `detect_arbitrage(listing, price_data)` — if item is cheaper on CSFloat than it nets elsewhere after fees, returns description of the spread

## Config knobs (config.py)
```python
DEAL_THRESHOLD_PCT    = 15.0   # lower to see more deals (try 10.0)
MIN_OPPORTUNITY_SCORE = 40.0   # lower to see more deals (try 30.0)
MAX_BID_USD           = 40.0   # per-item cap
TOTAL_BUDGET_USD      = 100.0  # hard lifetime cap
BID_COOLDOWN_SECS     = 60     # seconds between bids
AUCTION_POLL_SECS     = 60     # CSFloat poll interval
PRICE_REFRESH_SECS    = 300    # Skinport cache refresh
PLATFORM_FEES         = {"csfloat": 0.02, "skinport": 0.12, "dmarket": 0.05}
```

## .env file
```
CSFLOAT_API_KEY=<your key>
DISCORD_WEBHOOK_URL=<your webhook>
DRY_RUN=true
```
Set `DRY_RUN=false` only when ready to spend real money.

## Running
```powershell
cd D:\MARKETSCAN\cs2_sniper
pip install -r requirements.txt
python main.py
```

## Known issues / open items
1. **CSFloat buy-now purchase endpoint** — `POST /v1/listings/{id}/buy` is assumed. Verify against CSFloat docs before enabling live mode.
2. **DMarket API** — public endpoint, no key needed currently. May require auth in future or for higher volume.
3. **Skinport rate limit** — 1 req/min unauthenticated. Bot refreshes every 5 min so this is fine. Requires `Accept-Encoding: br` header (Brotli).
4. **CSFloat rate limiting** — bot makes one call per 60 seconds. If 429s persist after a fresh start, the IP is in a cooldown window from a previous session — wait 10 min.
5. **`state.json`** — delete this file to reset the budget counter between test sessions.

## What's NOT implemented yet
- Sticker value on skins (a $0.10 skin with a $500 sticker looks cheap but isn't)
- Pattern/paint seed value (some patterns are worth multiples of base price)
- Automatic relisting / sell-side execution
- Web dashboard or persistent deal history UI
