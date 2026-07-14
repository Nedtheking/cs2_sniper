"""
Typed data models for the CS2 market intelligence tool.
"""

from dataclasses import dataclass, field
from typing import Optional


# ─── Market data ──────────────────────────────────────────────────────────────

@dataclass
class PriceData:
    """
    Cross-platform price snapshot for a single item.
    All prices in USD.
    """
    name: str
    csfloat_ref:       Optional[float] = None  # CSFloat's own reference price
    skinport_min:      Optional[float] = None  # cheapest current Skinport listing
    skinport_median:   Optional[float] = None  # Skinport median price
    dmarket_min:       Optional[float] = None  # cheapest current DMarket listing
    source_count:      int = 0                 # how many sources contributed

    @property
    def fair_value(self) -> Optional[float]:
        """
        Equal-weighted average across available sources.
        This is our 'true market value' — independent of CSFloat's stale model.
        """
        prices = [
            p for p in [self.csfloat_ref, self.skinport_median, self.dmarket_min]
            if p and p > 0
        ]
        if not prices:
            return None
        self.source_count = len(prices)
        return sum(prices) / len(prices)

    @property
    def floor(self) -> Optional[float]:
        """Absolute cheapest available across all sources right now."""
        prices = [
            p for p in [self.csfloat_ref, self.skinport_min, self.dmarket_min]
            if p and p > 0
        ]
        return min(prices) if prices else None


# ─── CSFloat listing ──────────────────────────────────────────────────────────

@dataclass
class Listing:
    """A single CSFloat listing (auction or buy-now)."""
    id:            str
    name:          str
    float_val:     float
    wear_name:     str
    rarity_name:   str
    category:      str
    price_usd:     float   # current bid (auction) or asking price (buy-now)
    ref_price_usd: float   # CSFloat's own reference (used as one price source)
    ref_quantity:  int     # similar items on CSFloat — liquidity proxy
    listing_type:  str     # "auction" | "buy_now"
    type_name:     str     # "Skin" | "Music Kit" | "Sticker" | "Graffiti" etc.
    url:           str
    # Market (Steam) prices of each sticker applied to this item, in USD.
    # Used to add a small, rarity-scaled premium to fair value (buy-now only).
    sticker_prices_usd: list[float] = field(default_factory=list)


# ─── Deal evaluation ──────────────────────────────────────────────────────────

@dataclass
class Deal:
    """A listing that has passed all filters and scored above the threshold."""
    listing:           Listing
    price_data:        PriceData
    fair_value:        float   # computed true market value
    discount_pct:      float   # how far below fair_value the current price is
    float_score:       float   # 0–1 quality within wear tier (1 = best possible float)
    opportunity_score: float   # 0–100 combined score
    recommended_bid:   float   # calculated safe bid amount
    sticker_premium_usd: float = 0.0   # rarity-scaled sticker value added to fair_value


# ─── Sell analysis ────────────────────────────────────────────────────────────

@dataclass
class PlatformSellOption:
    """Fee-adjusted sell outcome for one platform."""
    platform:    str
    list_at:     float  # recommended listing price
    fee_pct:     float  # platform's seller fee
    net_usd:     float  # what you actually receive after fee

@dataclass
class SellAnalysis:
    """
    For a given item at a target price, shows the best platform to list on
    after factoring in each platform's seller fee.
    """
    name:          str
    float_val:     float
    fair_value:    float
    options:       list[PlatformSellOption] = field(default_factory=list)

    @property
    def best(self) -> Optional[PlatformSellOption]:
        return max(self.options, key=lambda o: o.net_usd) if self.options else None


# ─── Execution record ─────────────────────────────────────────────────────────

@dataclass
class BidRecord:
    """Persisted record of every bid/buy attempted."""
    timestamp:         str
    listing_id:        str
    name:              str
    float_val:         float
    amount_usd:        float
    fair_value:        float
    discount_pct:      float
    opportunity_score: float
    listing_type:      str
    dry_run:           bool
    success:           bool
