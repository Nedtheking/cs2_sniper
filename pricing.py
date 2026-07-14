"""
Cross-platform price engine.

Sources
-------
Skinport  — free bulk endpoint, no auth. Refreshed every PRICE_REFRESH_SECS.
DMarket   — per-item lookup, on-demand only for flagged candidates.
CSFloat   — reference.price already embedded in every listing (no extra call).

Why not trust CSFloat's own "deal %" metric
-------------------------------------------
CSFloat evaluates deal % at listing time using a stale AI model and does not
recompute when the price is updated. Their reference.price is still useful as
a data point, but we compute our own fair_value across three sources so our
signal is always current.
"""

import asyncio
import logging
import aiohttp
from models import PriceData

logger = logging.getLogger(__name__)

# ─── Skinport ─────────────────────────────────────────────────────────────────

_skinport: dict[str, dict] = {}   # { name: {min, median, qty} }


async def refresh_skinport(session: aiohttp.ClientSession) -> None:
    """Bulk-fetch all CS2 prices from Skinport. Prices returned in full USD."""
    global _skinport
    params = {"app_id": "730", "currency": "USD"}
    try:
        async with session.get(
            "https://api.skinport.com/v1/items",
            params=params,
            headers={"Accept-Encoding": "br"},
            timeout=aiohttp.ClientTimeout(total=45),
        ) as r:
            if r.status == 429:
                logger.warning("Skinport rate-limited — keeping stale cache.")
                return
            if r.status != 200:
                logger.error("Skinport error: %d", r.status)
                return
            items: list[dict] = await r.json()

        cache: dict[str, dict] = {}
        for it in items:
            name = it.get("market_hash_name", "")
            mn   = it.get("min_price") or 0.0
            med  = it.get("median_price") or it.get("mean_price") or mn
            qty  = it.get("quantity") or 0
            if name and mn > 0:
                cache[name] = {"min": float(mn), "median": float(med), "qty": int(qty)}
        _skinport = cache
        logger.info("Skinport cache refreshed — %d items.", len(_skinport))
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        # A slow/timed-out Skinport call must NOT crash the bot — keep stale cache.
        logger.warning("Skinport fetch failed (%s) — keeping stale cache.", type(exc).__name__)
    except Exception as exc:
        logger.error("Skinport unexpected error: %s — keeping stale cache.", exc)


def skinport_size() -> int:
    return len(_skinport)


# ─── DMarket ──────────────────────────────────────────────────────────────────

async def _dmarket_min(session: aiohttp.ClientSession, name: str) -> float | None:
    """Cheapest current DMarket listing for this item, in USD. On-demand only."""
    params = {
        "gameId": "a8db", "currency": "USD",
        "title": name, "limit": "1",
        "orderBy": "price", "orderDir": "asc",
    }
    try:
        async with session.get(
            "https://api.dmarket.com/exchange/v1/market/items",
            params=params,
            timeout=aiohttp.ClientTimeout(total=8),
        ) as r:
            if r.status != 200:
                return None
            data  = await r.json()
            objs  = data.get("objects") or []
            if not objs:
                return None
            raw = objs[0].get("price", {})
            usd = raw.get("USD") or raw.get("amount") or raw.get("price")
            if usd is None:
                return None
            p = float(usd)
            return p / 100.0 if p > 5000 else p   # normalise cents vs dollars
    except Exception as exc:
        logger.debug("DMarket lookup failed for %s: %s", name, exc)
        return None


# ─── Combined price snapshot ──────────────────────────────────────────────────

async def get_price_data(
    session: aiohttp.ClientSession,
    name: str,
    csfloat_ref_usd: float,
) -> PriceData:
    """
    Build a PriceData for one item.
    CSFloat ref is injected (already in listing data — free).
    DMarket is fetched on-demand.
    Skinport comes from the in-memory bulk cache.
    """
    sp = _skinport.get(name)

    dm_price = await _dmarket_min(session, name)

    return PriceData(
        name           = name,
        csfloat_ref    = csfloat_ref_usd if csfloat_ref_usd > 0 else None,
        skinport_min   = sp["min"]    if sp else None,
        skinport_median= sp["median"] if sp else None,
        dmarket_min    = dm_price,
    )


def get_skinport_qty(name: str) -> int:
    sp = _skinport.get(name)
    return sp["qty"] if sp else 0
