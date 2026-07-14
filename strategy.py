"""
Deal evaluation and opportunity scoring.

Scoring model (0–100)
---------------------
discount_score  (60 pts max) — how far below fair_value the listing is
float_score     (20 pts max) — float position quality within wear tier
liquidity_score (20 pts max) — how many units are actively listed

A score ≥ MIN_OPPORTUNITY_SCORE and discount ≥ DEAL_THRESHOLD_PCT
is required before the bot will act.
"""

import logging
from models import Listing, PriceData, Deal
from config import (
    ALLOWED_RARITIES, ALLOWED_WEAR_NAMES, ALLOWED_ITEM_TYPES, MIN_LIQUIDITY,
    DEAL_THRESHOLD_PCT, MIN_OPPORTUNITY_SCORE,
    MAX_BID_FRACTION, MAX_BID_USD,
    W_DISCOUNT, W_FLOAT, W_LIQUIDITY,
    CONSIDER_STICKERS, STICKER_APPLY_TO_AUCTIONS, STICKER_VALUE_TIERS,
)

logger = logging.getLogger(__name__)

# Float ranges per wear tier
_WEAR_RANGES: dict[str, tuple[float, float]] = {
    "Factory New":  (0.00, 0.07),
    "Minimal Wear": (0.07, 0.15),
}

# Tiers sorted high-threshold first so the first match is the right factor.
_STICKER_TIERS = sorted(STICKER_VALUE_TIERS, key=lambda t: t[0], reverse=True)


def _sticker_factor(price_usd: float) -> float:
    """Realization factor for one sticker, by its own market price (rarity proxy)."""
    for threshold, factor in _STICKER_TIERS:
        if price_usd >= threshold:
            return factor
    return 0.0


def _sticker_premium(listing: Listing) -> float:
    """
    Rarity-scaled premium that applied stickers add to a gun's fair value.
    Sum over stickers of (sticker_market_price * its tier factor). 1-5% each.
    Returns 0 for auctions (per config) and for items with no stickers.
    """
    if not CONSIDER_STICKERS:
        return 0.0
    if listing.listing_type == "auction" and not STICKER_APPLY_TO_AUCTIONS:
        return 0.0
    return sum(p * _sticker_factor(p) for p in listing.sticker_prices_usd)


def _float_position_score(listing: Listing) -> float:
    """
    Returns 0–1 indicating float quality within wear tier.
    1.0 = lowest possible float for this tier (best).
    0.0 = highest possible float (worst within tier).
    """
    r = _WEAR_RANGES.get(listing.wear_name)
    if r is None:
        return 0.5
    lo, hi = r
    span = hi - lo
    if span <= 0:
        return 0.5
    # How close to the bottom of the range
    return max(0.0, min(1.0, (hi - listing.float_val) / span))


def _liquidity_score(listing: Listing, skinport_qty: int) -> float:
    """
    Returns 0–1 based on total items available across platforms.
    Caps at 20 listings (beyond that, liquidity isn't a differentiator).
    """
    total = listing.ref_quantity + skinport_qty
    return min(total / 20.0, 1.0)


def evaluate(
    listing: Listing,
    price_data: PriceData,
    skinport_qty: int,
) -> Deal | None:
    """
    Run a listing through all filters and scoring.
    Returns a Deal if it passes, None otherwise.
    """

    # ── Hard filters ────────────────────────────────────────────────────────
    is_special_type = listing.type_name in ALLOWED_ITEM_TYPES  # music kit or sticker

    if not is_special_type:
        # Skin-specific filters
        if not any(r.lower() in listing.rarity_name.lower() for r in ALLOWED_RARITIES):
            return None
        if listing.wear_name not in ALLOWED_WEAR_NAMES:
            return None
        if "knife" in listing.category.lower() or listing.name.startswith("★"):
            return None
    if listing.ref_quantity < MIN_LIQUIDITY and skinport_qty < MIN_LIQUIDITY:
        return None
    if listing.price_usd <= 0:
        return None

    # ── Price check ─────────────────────────────────────────────────────────
    base_fair_value = price_data.fair_value
    if not base_fair_value or base_fair_value <= 0:
        logger.debug("Skip %-50s  no price data (sources=%d)", listing.name, price_data.source_count)
        return None

    # Add a small, rarity-scaled sticker premium (buy-now only; 0 on auctions).
    sticker_premium = _sticker_premium(listing)
    fair_value = base_fair_value + sticker_premium

    discount_pct = (fair_value - listing.price_usd) / fair_value * 100.0
    if discount_pct < DEAL_THRESHOLD_PCT:
        return None

    # ── Scoring ─────────────────────────────────────────────────────────────
    # Discount component: caps at 40% discount for full points
    d_score = min(discount_pct / 40.0, 1.0) * 100.0 * W_DISCOUNT

    # Float quality component
    f_score = _float_position_score(listing) * 100.0 * W_FLOAT

    # Liquidity component
    l_score = _liquidity_score(listing, skinport_qty) * 100.0 * W_LIQUIDITY

    opportunity_score = d_score + f_score + l_score

    if opportunity_score < MIN_OPPORTUNITY_SCORE:
        return None

    # ── Bid amount ───────────────────────────────────────────────────────────
    max_bid = min(MAX_BID_FRACTION * fair_value, MAX_BID_USD)
    recommended_bid = min(listing.price_usd * 1.01, max_bid)  # just above current price
    if recommended_bid <= 0 or recommended_bid > max_bid:
        return None

    return Deal(
        listing           = listing,
        price_data        = price_data,
        fair_value        = fair_value,
        discount_pct      = discount_pct,
        float_score       = _float_position_score(listing),
        opportunity_score = opportunity_score,
        recommended_bid   = recommended_bid,
        sticker_premium_usd = sticker_premium,
    )
