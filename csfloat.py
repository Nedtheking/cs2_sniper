"""
CSFloat API client.

Auth:  Authorization: <api_key>  (no Bearer prefix)
Prices in API responses are in cents (USD x 100).

Docs: https://csfloat.com/docs

NOTE on 429s:
CSFloat sits behind Cloudflare. A *first* request returning 429/403 is almost
never a real per-key rate limit — it's usually Cloudflare challenging a client
that looks like a bot (no/again default User-Agent). We therefore send a
browser-like User-Agent, respect the server's Retry-After header instead of
guessing, and log the response headers (cf-ray / server / retry-after) on the
first block so the real cause is visible in the log.
"""

import logging
import time
import aiohttp
from models import Listing
from config import CSFLOAT_API_KEY, CSFLOAT_USER_AGENT

logger = logging.getLogger(__name__)

BASE = "https://csfloat.com/api/v1"

# Browser-like headers. The User-Agent is the important one for getting past
# Cloudflare; without it aiohttp identifies itself as "Python/aiohttp" and is
# frequently challenged.
HEADERS = {
    "Authorization":   CSFLOAT_API_KEY,
    "User-Agent":      CSFLOAT_USER_AGENT,
    "Accept":          "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}
# Content-Type only matters on requests with a body (the POST execute calls).
POST_HEADERS = {**HEADERS, "Content-Type": "application/json"}

TIMEOUT = aiohttp.ClientTimeout(total=20)


# --- Rate-limit backoff state ---
# Used only when the server gives us no Retry-After to honour. Doubles on each
# consecutive block, resets after a successful response.
_backoff_secs       = 0.0
_rate_limited_until = 0.0
# CSFloat's limit is roughly hourly (community estimate ~200 req/hr), and a 429
# returns no Retry-After, so a block means "wait minutes, not seconds." Start at
# 2 minutes and double up to 10.
_BACKOFF_BASE       = 120.0
_BACKOFF_MAX        = 1800.0   # 30 min cap: if CSFloat has issued a longer ban,
                               # stop poking it every few minutes (that can keep
                               # the ban alive). 120s -> 240 -> 480 -> 960 -> 1800.

# Log full block diagnostics only the first time, then stay quiet to avoid spam.
_diag_logged = False


def _is_rate_limited():
    return time.time() < _rate_limited_until


# --- Cooldown persistence (so a restart doesn't immediately re-hammer) ---

def get_cooldown_until() -> float:
    return _rate_limited_until


def get_backoff() -> float:
    return _backoff_secs


def restore_cooldown(until_epoch: float, backoff: float = 0.0) -> float:
    """
    Re-apply a cooldown saved from a previous run. Returns the number of
    seconds still remaining (0 if the cooldown has already expired).
    """
    global _rate_limited_until, _backoff_secs
    if until_epoch and until_epoch > time.time():
        _rate_limited_until = float(until_epoch)
        _backoff_secs = float(backoff) or _BACKOFF_BASE
        return _rate_limited_until - time.time()
    return 0.0


def _on_blocked(status, headers=None, body=""):
    """
    Called on a 429/403. Honour Retry-After if present; otherwise exponential
    backoff. On the first block, dump the response headers so a Cloudflare
    challenge is distinguishable from a genuine API rate limit.
    """
    global _backoff_secs, _rate_limited_until, _diag_logged

    headers = headers or {}
    retry_after = headers.get("Retry-After")

    wait = None
    if retry_after:
        try:
            wait = float(retry_after)
        except (TypeError, ValueError):
            wait = None

    if wait is None:
        _backoff_secs = min(_backoff_secs * 2 if _backoff_secs else _BACKOFF_BASE, _BACKOFF_MAX)
        wait = _backoff_secs
    else:
        _backoff_secs = wait

    _rate_limited_until = time.time() + wait

    if not _diag_logged:
        _diag_logged = True
        cf_ray = headers.get("cf-ray") or headers.get("CF-RAY") or "-"
        server = headers.get("Server") or headers.get("server") or "-"
        logger.warning(
            "CSFloat blocked (HTTP %s). server=%s cf-ray=%s retry-after=%s | body: %s",
            status, server, cf_ray, retry_after or "-", (body or "")[:200].replace("\n", " "),
        )
        if "too many requests" in (body or "").lower() or status == 429:
            logger.warning(
                "  ^ Genuine CSFloat rate limit (their hourly budget, ~200 req/hr). "
                "This is NOT a User-Agent/Cloudflare issue. The cooldown is now persisted "
                "across restarts — let it sit; do not relaunch repeatedly, that only extends it."
            )
        elif status == 403:
            logger.warning("  ^ HTTP 403 — key may be rejected. Check CSFLOAT_API_KEY.")

    logger.warning(
        "CSFloat backing off %.0f s (next attempt %s).",
        wait, time.strftime("%H:%M:%S", time.localtime(_rate_limited_until)),
    )


def _on_success():
    global _backoff_secs
    _backoff_secs = 0.0


# --- Listing parser ---

def _parse_listing(raw, listing_type):
    try:
        item = raw.get("item", {})
        ref  = raw.get("reference", {})
        lid  = raw.get("id", "")

        price_cents = (
            raw.get("min_offer_price")
            or raw.get("price")
            or ref.get("predicted_price")
            or ref.get("base_price")
            or 0
        )

        ref_cents = (
            ref.get("predicted_price")
            or ref.get("base_price")
            or 0
        )

        # Sticker market (Steam) prices, in USD. CSFloat embeds these per listing.
        sticker_prices_usd = []
        for s in (item.get("stickers") or []):
            scm = s.get("scm") or {}
            cents = scm.get("price") or 0
            if cents and cents > 0:
                sticker_prices_usd.append(cents / 100.0)

        return Listing(
            id            = lid,
            name          = item.get("market_hash_name", ""),
            float_val     = float(item.get("float_value", 0.0)),
            wear_name     = item.get("wear_name", ""),
            rarity_name   = item.get("rarity_name") or item.get("rarity", ""),
            category      = item.get("category", ""),
            price_usd     = price_cents / 100.0,
            ref_price_usd = ref_cents / 100.0,
            ref_quantity  = ref.get("quantity") or 0,
            listing_type  = listing_type,
            type_name     = item.get("type_name") or item.get("type", "Skin"),
            url           = f"https://csfloat.com/item/{lid}",
            sticker_prices_usd = sticker_prices_usd,
        )
    except Exception as exc:
        logger.debug("Failed to parse listing: %s", exc)
        return None


# --- Fetch ---

async def fetch_listings(session, limit=50):
    """
    Single combined fetch -- returns both auctions and buy-now listings.
    Returns [] silently if still within an active backoff window.
    """
    if _is_rate_limited():
        remaining = _rate_limited_until - time.time()
        logger.debug("CSFloat: in backoff window -- %.0f s remaining, skipping.", remaining)
        return []

    params = {"sort_by": "most_recent", "limit": limit}  # combined auctions + buy-now
    try:
        async with session.get(
            BASE + "/listings", headers=HEADERS, params=params, timeout=TIMEOUT
        ) as r:
            if r.status in (429, 403):
                body = ""
                try:
                    body = await r.text()
                except Exception:
                    pass
                _on_blocked(r.status, r.headers, body)
                return []
            if r.status != 200:
                logger.error("CSFloat listings error: %d -- %s", r.status, (await r.text())[:200])
                return []
            data = await r.json()
            raws = data.get("data", data) if isinstance(data, dict) else data
            if not isinstance(raws, list):
                logger.error("CSFloat: unexpected response shape (type=%s).", type(raws).__name__)
                return []
            results = [_parse_listing(raw, raw.get("type", "buy_now")) for raw in raws]
            listings = [l for l in results if l and l.name]
            _on_success()
            logger.debug("CSFloat fetch ok: %d raw -> %d usable listings.", len(raws), len(listings))
            return listings
    except aiohttp.ClientError as exc:
        logger.error("CSFloat network error: %s", exc)
        return []
    except Exception as exc:
        logger.error("CSFloat unexpected error: %s", exc)
        return []


# --- Execute ---

async def place_bid(session, listing_id, cents):
    """Place an auction bid. Returns True on success."""
    url = f"{BASE}/listings/{listing_id}/bid"
    try:
        async with session.post(
            url, headers=POST_HEADERS, json={"price": cents}, timeout=TIMEOUT
        ) as r:
            if r.status in (429, 403):
                _on_blocked(r.status, r.headers, await r.text())
                return False
            if r.status in (200, 201):
                return True
            logger.error("Bid failed [%s]: %d -- %s", listing_id, r.status, (await r.text())[:200])
            return False
    except aiohttp.ClientError as exc:
        logger.error("Bid error [%s]: %s", listing_id, exc)
        return False


async def purchase(session, listing_id):
    """
    Instant-buy a buy-now listing.
    NOTE: Verify this endpoint in CSFloat docs before going live.
    Assumed: POST /v1/listings/{id}/buy
    """
    url = f"{BASE}/listings/{listing_id}/buy"
    try:
        async with session.post(
            url, headers=POST_HEADERS, json={}, timeout=TIMEOUT
        ) as r:
            if r.status in (429, 403):
                _on_blocked(r.status, r.headers, await r.text())
                return False
            if r.status in (200, 201):
                return True
            logger.error("Purchase failed [%s]: %d -- %s", listing_id, r.status, (await r.text())[:200])
            return False
    except aiohttp.ClientError as exc:
        logger.error("Purchase error [%s]: %s", listing_id, exc)
        return False
