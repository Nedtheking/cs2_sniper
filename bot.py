"""
Main scan loop.

Each cycle:
  1. Refresh Skinport price cache (every PRICE_REFRESH_SECS)
  2. Fetch CSFloat auctions  (every AUCTION_POLL_SECS)
  3. Fetch CSFloat buy-now   (every BUYNOW_POLL_SECS)
  4. Evaluate each listing via strategy.evaluate()
  5. On a Deal: check budget/cooldown → execute → notify → save state
  6. Detect cross-market arbitrage and notify separately
  7. Print hourly summary
"""

import asyncio
import logging
import random
import time
from datetime import datetime

import aiohttp

import csfloat
import pricing
import strategy
import notifier
from models import BidRecord, Listing
from sell_advisor import detect_arbitrage
from state import BotState
from config import (
    DRY_RUN, TOTAL_BUDGET_USD,
    BID_COOLDOWN_SECS, MAX_BID_USD,
    AUCTION_POLL_SECS,
    PRICE_REFRESH_SECS, SUMMARY_SECS,
    POLL_JITTER_SECS,
)

logger = logging.getLogger(__name__)


async def _execute(
    session: aiohttp.ClientSession,
    deal,
    state: BotState,
) -> None:
    listing = deal.listing
    bid_amount = min(deal.recommended_bid, state.remaining)

    if bid_amount <= 0:
        logger.warning("⛔ Insufficient budget for %s", listing.name)
        return

    # Cooldown
    elapsed = time.time() - state.last_bid_time
    if elapsed < BID_COOLDOWN_SECS:
        logger.info("  Cooldown: %.0fs remaining.", BID_COOLDOWN_SECS - elapsed)
        return

    bid_cents = int(bid_amount * 100)
    success = False

    if DRY_RUN:
        logger.info(
            "  [DRY RUN] Would %s $%.2f on %s | score=%.0f | disc=%.1f%%",
            "bid" if listing.listing_type == "auction" else "buy",
            bid_amount, listing.name,
            deal.opportunity_score, deal.discount_pct,
        )
        success = True
    else:
        if listing.listing_type == "auction":
            success = await csfloat.place_bid(session, listing.id, bid_cents)
        else:
            success = await csfloat.purchase(session, listing.id)

        if success:
            logger.info(
                "  ✅ %s $%.2f on %s | score=%.0f | disc=%.1f%% | spent=$%.2f/$%.2f",
                "BID" if listing.listing_type == "auction" else "BOUGHT",
                bid_amount, listing.name,
                deal.opportunity_score, deal.discount_pct,
                state.total_spent + bid_amount, TOTAL_BUDGET_USD,
            )
        else:
            logger.error("  ❌ Execution failed for %s", listing.id)

    record = BidRecord(
        timestamp         = datetime.now().isoformat(),
        listing_id        = listing.id,
        name              = listing.name,
        float_val         = listing.float_val,
        amount_usd        = bid_amount,
        fair_value        = deal.fair_value,
        discount_pct      = deal.discount_pct,
        opportunity_score = deal.opportunity_score,
        listing_type      = listing.listing_type,
        dry_run           = DRY_RUN,
        success           = success,
    )
    state.record_bid(record)
    state.executed += 1

    if success:
        state.last_bid_time = time.time()
        await notifier.send_deal_alert(session, deal)


async def _process(
    session: aiohttp.ClientSession,
    listing: Listing,
    state: BotState,
) -> None:
    if listing.id in state.seen_ids:
        return
    state.seen_ids.add(listing.id)
    state.scanned += 1

    # Build cross-platform price snapshot
    price_data = await pricing.get_price_data(
        session, listing.name, listing.ref_price_usd
    )
    sp_qty = pricing.get_skinport_qty(listing.name)

    # Evaluate deal
    deal = strategy.evaluate(listing, price_data, sp_qty)

    if deal:
        state.flagged += 1
        sticker_note = (
            f"  (+${deal.sticker_premium_usd:.2f} sticker)" if deal.sticker_premium_usd > 0 else ""
        )
        logger.info(
            "⚡ DEAL  %-50s  score=%.0f  disc=%.1f%%  float=%.6f  $%.2f→fv$%.2f%s\n         %s",
            listing.name, deal.opportunity_score, deal.discount_pct,
            listing.float_val, listing.price_usd, deal.fair_value, sticker_note, listing.url,
        )

        # Check for cross-market arbitrage
        arb = detect_arbitrage(listing, price_data)
        if arb:
            logger.info("  💰 Arbitrage: %s", arb)
            await notifier.send_arbitrage_alert(session, deal, arb)

        if not state.budget_exhausted:
            await _execute(session, deal, state)


async def run() -> None:
    state = BotState()

    logger.info(
        "Bot started | mode=%s | budget=$%.2f remaining | %d bids in history",
        "DRY RUN" if DRY_RUN else "⚡ LIVE",
        state.remaining,
        len(state.bid_history),
    )

    if state.budget_exhausted:
        logger.error("Budget already exhausted ($%.2f spent). Reset state.json to restart.", state.total_spent)
        return

    # Respect any CSFloat cooldown left over from a previous run so we don't
    # immediately re-trip the rolling rate-limit penalty on restart.
    remaining = csfloat.restore_cooldown(state.csfloat_cooldown_until, state.csfloat_backoff)
    if remaining > 0:
        logger.warning(
            "CSFloat still cooling down from a previous run — waiting %.0f s before first fetch. "
            "Tip: stop restarting; let it clear.", remaining,
        )

    async with aiohttp.ClientSession() as session:
        while True:
            if state.budget_exhausted:
                logger.info("Budget exhausted — shutting down.")
                logger.info(state.hourly_summary(DRY_RUN))
                break

            # Whole cycle is guarded: a transient network/parse error logs and the
            # loop continues, so the bot survives unattended overnight runs.
            try:
                now = time.time()

                # ── Refresh Skinport cache ────────────────────────────────────
                if now - state.last_price_refresh >= PRICE_REFRESH_SECS:
                    await pricing.refresh_skinport(session)
                    state.last_price_refresh = time.time()
                    if pricing.skinport_size() == 0:
                        logger.warning("Skinport cache empty — check connectivity.")

                # ── Scan CSFloat (auctions + buy-now in one call) ─────────────
                if now - state.last_auction_poll >= AUCTION_POLL_SECS + random.uniform(0, POLL_JITTER_SECS):
                    listings = await csfloat.fetch_listings(session)
                    logger.debug("CSFloat fetched: %d listings", len(listings))
                    for l in listings:
                        await _process(session, l, state)
                    state.last_auction_poll = time.time()

                    # Persist CSFloat's cooldown if it changed, so a restart honours it.
                    cd = csfloat.get_cooldown_until()
                    if cd != state.csfloat_cooldown_until:
                        state.csfloat_cooldown_until = cd
                        state.csfloat_backoff = csfloat.get_backoff()
                        state.save()

                # ── Hourly summary ────────────────────────────────────────────
                if now - state.last_summary >= SUMMARY_SECS:
                    logger.info(state.hourly_summary(DRY_RUN))
                    state.last_summary = time.time()

            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Cycle error (%s: %s) — continuing.", type(exc).__name__, exc)

            await asyncio.sleep(5)
