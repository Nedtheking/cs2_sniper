"""
Discord webhook notifications.

Two embed types:
  1. Deal alert  — a buy opportunity was found (dry-run or live)
  2. Sell alert  — cross-market arbitrage detected (item cheaper here, sells higher elsewhere)
"""

import logging
import aiohttp
from models import Deal
from config import DISCORD_WEBHOOK_URL, DRY_RUN

logger = logging.getLogger(__name__)


async def _post(session: aiohttp.ClientSession, payload: dict) -> None:
    if not DISCORD_WEBHOOK_URL:
        return
    try:
        async with session.post(
            DISCORD_WEBHOOK_URL,
            json=payload,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            if r.status not in (200, 204):
                logger.warning("Discord returned %d", r.status)
    except aiohttp.ClientError as exc:
        logger.warning("Discord error: %s", exc)


async def send_deal_alert(session: aiohttp.ClientSession, deal: Deal) -> None:
    l   = deal.listing
    pd  = deal.price_data
    tag = "🧪 DRY RUN" if DRY_RUN else "✅ BID PLACED"

    sources = []
    if pd.csfloat_ref:    sources.append(f"CSFloat ref ${pd.csfloat_ref:.2f}")
    if pd.skinport_median: sources.append(f"Skinport med ${pd.skinport_median:.2f}")
    if pd.dmarket_min:    sources.append(f"DMarket min ${pd.dmarket_min:.2f}")

    embed = {
        "title": f"{tag} — {l.name}",
        "color": 0xF1C40F if DRY_RUN else 0x2ECC71,
        "fields": [
            {"name": "Float",             "value": f"`{l.float_val:.8f}`",                "inline": True},
            {"name": "Wear",              "value": l.wear_name,                            "inline": True},
            {"name": "Type",              "value": l.listing_type.replace("_", " ").title(),"inline": True},
            {"name": "Current Price",     "value": f"**${l.price_usd:.2f}**",              "inline": True},
            {"name": "Fair Value",        "value": f"${deal.fair_value:.2f}",              "inline": True},
            {"name": "Discount",          "value": f"**{deal.discount_pct:.1f}%** below market", "inline": True},
            {"name": "Opportunity Score", "value": f"{deal.opportunity_score:.0f} / 100",  "inline": True},
            {"name": "Float Score",       "value": f"{deal.float_score * 100:.0f} / 100",  "inline": True},
            {"name": "Recommended Bid",   "value": f"${deal.recommended_bid:.2f}",         "inline": True},
            {"name": "Price Sources",     "value": " · ".join(sources) or "—",             "inline": False},
            {"name": "Link",              "value": f"[View on CSFloat]({l.url})",          "inline": False},
        ],
        "footer": {"text": f"CS2 Market Intelligence · {'DRY RUN' if DRY_RUN else 'LIVE'}"},
    }
    await _post(session, {"embeds": [embed]})


async def send_arbitrage_alert(
    session: aiohttp.ClientSession,
    deal: Deal,
    arb_description: str,
) -> None:
    l = deal.listing
    embed = {
        "title": f"💰 ARBITRAGE — {l.name}",
        "color": 0x9B59B6,
        "fields": [
            {"name": "Buy on CSFloat",  "value": f"${l.price_usd:.2f}",  "inline": True},
            {"name": "Float",           "value": f"`{l.float_val:.8f}`", "inline": True},
            {"name": "Opportunity",     "value": arb_description,        "inline": False},
            {"name": "Link",            "value": f"[View listing]({l.url})", "inline": False},
        ],
        "footer": {"text": "CS2 Market Intelligence"},
    }
    await _post(session, {"embeds": [embed]})
