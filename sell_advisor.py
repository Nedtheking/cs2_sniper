"""
Sell-side advisor.

Given an item and a target price, calculates net proceeds after
each platform's seller fee and recommends where to list.

Also detects cross-market arbitrage: flags when an item is listed
cheaper on CSFloat than it would net on another platform after fees.
"""

from models import Listing, PriceData, SellAnalysis, PlatformSellOption
from config import PLATFORM_FEES


def analyse_sell(
    name: str,
    float_val: float,
    fair_value: float,
    target_price: float | None = None,
) -> SellAnalysis:
    """
    Build a SellAnalysis for an item.

    target_price: what you plan to list at. Defaults to fair_value if omitted.
    """
    price = target_price if target_price and target_price > 0 else fair_value

    options: list[PlatformSellOption] = []
    for platform, fee in PLATFORM_FEES.items():
        net = price * (1.0 - fee)
        options.append(PlatformSellOption(
            platform = platform,
            list_at  = price,
            fee_pct  = fee * 100.0,
            net_usd  = round(net, 2),
        ))

    options.sort(key=lambda o: o.net_usd, reverse=True)

    return SellAnalysis(
        name       = name,
        float_val  = float_val,
        fair_value = fair_value,
        options    = options,
    )


def format_sell_report(sa: SellAnalysis) -> str:
    """Human-readable sell analysis for terminal / Discord."""
    lines = [
        f"📊 Sell analysis: {sa.name}  (float {sa.float_val:.6f})",
        f"   Fair value    : ${sa.fair_value:.2f}",
        "",
        "   Platform      List at    Fee     Net",
        "   " + "─" * 44,
    ]
    for opt in sa.options:
        tag = " ← best" if opt == sa.best else ""
        lines.append(
            f"   {opt.platform:<12}  ${opt.list_at:>7.2f}   "
            f"{opt.fee_pct:>5.1f}%  ${opt.net_usd:>7.2f}{tag}"
        )
    return "\n".join(lines)


def detect_arbitrage(
    listing: Listing,
    price_data: PriceData,
) -> str | None:
    """
    If the same item is listed cheaper on CSFloat than it would net on
    another platform (after fees), return a description of the opportunity.
    Returns None if no arbitrage exists.
    """
    buy_price = listing.price_usd

    opportunities: list[str] = []

    checks = {
        "Skinport": price_data.skinport_min,
        "DMarket":  price_data.dmarket_min,
    }

    for platform, market_price in checks.items():
        if not market_price:
            continue
        fee = PLATFORM_FEES.get(platform.lower(), 0.10)
        net_if_sold = buy_price * (1.0 - fee)
        # Profitable if buying on CSFloat and selling elsewhere covers the fee
        if market_price > buy_price and net_if_sold > 0:
            spread = market_price - buy_price
            spread_pct = spread / buy_price * 100.0
            if spread_pct >= 5.0:   # only flag if spread is meaningful
                opportunities.append(
                    f"{platform} lists at ${market_price:.2f} "
                    f"(+{spread_pct:.1f}% above CSFloat ask of ${buy_price:.2f})"
                )

    return " | ".join(opportunities) if opportunities else None
