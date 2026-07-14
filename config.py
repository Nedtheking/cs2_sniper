import os
from dotenv import load_dotenv

load_dotenv()

# ─── Credentials ──────────────────────────────────────────────────────────────
CSFLOAT_API_KEY:      str  = os.getenv("CSFLOAT_API_KEY", "").strip()
DISCORD_WEBHOOK_URL:  str  = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
DRY_RUN:              bool = os.getenv("DRY_RUN", "true").strip().lower() != "false"

# ─── HTTP identity ────────────────────────────────────────────────────────────
# CSFloat is behind Cloudflare and challenges clients that don't look like a
# browser. Sending a real browser User-Agent is what gets past the 429/403.
# Override with USER_AGENT in .env if you ever need to.
CSFLOAT_USER_AGENT: str = os.getenv(
    "USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
)

# ─── Platform seller fees (decimal) ───────────────────────────────────────────
# Verify these before going live — fees change.
PLATFORM_FEES: dict[str, float] = {
    "csfloat":  0.02,   # 2%
    "skinport": 0.12,   # 12%
    "dmarket":  0.05,   # 5% (varies by item)
}

# ─── Item filters ─────────────────────────────────────────────────────────────
ALLOWED_RARITIES:   set[str] = {"Classified", "Covert"}
ALLOWED_WEAR_NAMES: set[str] = {"Factory New", "Minimal Wear"}
# Music kits and stickers bypass the rarity + wear filters (they don't have wear)
ALLOWED_ITEM_TYPES: set[str] = {"Music Kit", "Sticker"}
MIN_LIQUIDITY:      int = 5   # minimum ref_quantity on CSFloat to consider

# ─── Buy strategy ─────────────────────────────────────────────────────────────
DEAL_THRESHOLD_PCT:    float = 15.0   # min % below fair value
MIN_OPPORTUNITY_SCORE: float = 40.0   # min score (0–100) to act on
MAX_BID_FRACTION:      float = 0.70   # never bid above 70% of fair value
MAX_BID_USD:           float = 40.0   # hard per-item cap
TOTAL_BUDGET_USD:      float = 100.0
BUDGET_WARNING_USD:    float = 20.0   # warn when within this much of cap
BID_COOLDOWN_SECS:     int   = 60     # seconds between bids

# ─── Scoring weights (must sum to 1.0) ────────────────────────────────────────
W_DISCOUNT:   float = 0.60   # how far below market (main signal)
W_FLOAT:      float = 0.20   # float position quality within wear tier
W_LIQUIDITY:  float = 0.20   # how many units are listed (market depth)

# ─── Sticker valuation ────────────────────────────────────────────────────────
# OFF by default — fair value = the bare weapon, nothing else. Flip to True only
# if you ever want to factor sticker value back in (the tiers below are kept for
# that, but are ignored while this is False).
CONSIDER_STICKERS: bool = False

STICKER_APPLY_TO_AUCTIONS: bool = False   # ignore stickers on auctions (when on)
STICKER_VALUE_TIERS: list[tuple[float, float]] = [
    (1000.0, 0.05),   # >= $1000 sticker  -> 5%  (e.g. Katowice 2014 holos)
    ( 200.0, 0.04),   # >= $200           -> 4%
    (  50.0, 0.03),   # >= $50            -> 3%
    (   5.0, 0.02),   # >= $5             -> 2%
    (   0.0, 0.01),   # everything else   -> 1%
]

# ─── Polling intervals (seconds) ──────────────────────────────────────────────
AUCTION_POLL_SECS:  int = 60
BUYNOW_POLL_SECS:   int = 45
PRICE_REFRESH_SECS: int = 300
SUMMARY_SECS:       int = 3600
POLL_JITTER_SECS:   int = 8    # +0..N random seconds added to each poll gap
