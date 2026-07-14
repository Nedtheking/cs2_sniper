"""
Persistent bot state.

Budget tracking and bid history are saved to state.json after every bid.
This means a restart does NOT reset your spend — the $100 cap is real
across sessions, not just within one run.
"""

import json
import logging
import time
from dataclasses import asdict
from pathlib import Path
from models import BidRecord
from config import TOTAL_BUDGET_USD, BUDGET_WARNING_USD

logger = logging.getLogger(__name__)
STATE_FILE = Path("state.json")


class BotState:
    def __init__(self) -> None:
        self.total_spent:      float      = 0.0
        self.budget_exhausted: bool       = False
        self.bid_history:      list[dict] = []

        # CSFloat rate-limit cooldown — persisted so a restart respects an
        # active penalty instead of immediately firing another request (which
        # fails AND extends CSFloat's rolling "too many requests lately" window).
        self.csfloat_cooldown_until: float = 0.0
        self.csfloat_backoff:        float = 0.0

        # Runtime-only (not persisted)
        # Initialise polls to now so nothing fires until the first interval elapses.
        # This staggers startup and avoids hitting CSFloat twice in the same second.
        self.seen_ids:           set[str] = set()
        self.last_bid_time:      float    = 0.0
        self.last_auction_poll:  float    = 0.0          # fires immediately on first loop
        self.last_price_refresh: float    = 0.0          # price cache loads immediately on startup
        self.last_summary:       float    = time.time()

        # Per-hour counters
        self.scanned:  int = 0
        self.flagged:  int = 0
        self.executed: int = 0

        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load(self) -> None:
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text())
                self.total_spent  = float(data.get("total_spent", 0.0))
                self.bid_history  = data.get("bid_history", [])
                self.csfloat_cooldown_until = float(data.get("csfloat_cooldown_until", 0.0))
                self.csfloat_backoff        = float(data.get("csfloat_backoff", 0.0))
                if self.total_spent >= TOTAL_BUDGET_USD:
                    self.budget_exhausted = True
                logger.info(
                    "Loaded state: $%.2f spent, %d bids in history.",
                    self.total_spent, len(self.bid_history),
                )
            except Exception as exc:
                logger.warning("Could not load state.json: %s — starting fresh.", exc)

    def save(self) -> None:
        try:
            STATE_FILE.write_text(json.dumps({
                "total_spent": self.total_spent,
                "bid_history": self.bid_history,
                "csfloat_cooldown_until": self.csfloat_cooldown_until,
                "csfloat_backoff": self.csfloat_backoff,
            }, indent=2))
        except Exception as exc:
            logger.error("Failed to save state: %s", exc)

    # ── Budget helpers ────────────────────────────────────────────────────────

    @property
    def remaining(self) -> float:
        return max(0.0, TOTAL_BUDGET_USD - self.total_spent)

    def record_bid(self, record: BidRecord) -> None:
        if not record.dry_run and record.success:
            self.total_spent += record.amount_usd
            if self.total_spent >= TOTAL_BUDGET_USD:
                self.budget_exhausted = True
                logger.warning("⛔ Budget cap $%.2f reached — no more bids.", TOTAL_BUDGET_USD)
            elif self.remaining < BUDGET_WARNING_USD:
                logger.warning(
                    "⚠️  Budget warning: $%.2f remaining of $%.2f cap.",
                    self.remaining, TOTAL_BUDGET_USD,
                )
        self.bid_history.append(asdict(record))
        self.save()

    # ── Summary ───────────────────────────────────────────────────────────────

    def hourly_summary(self, dry_run: bool) -> str:
        from datetime import datetime
        bar = "=" * 62
        lines = [
            bar,
            f"  HOURLY SUMMARY  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"  Mode             : {'DRY RUN' if dry_run else '⚡ LIVE'}",
            f"  Listings scanned : {self.scanned}",
            f"  Deals flagged    : {self.flagged}",
            f"  Bids executed    : {self.executed}",
            f"  Spent this run   : ${self.total_spent:.2f} / ${TOTAL_BUDGET_USD:.2f}",
            f"  Budget remaining : ${self.remaining:.2f}",
            bar,
        ]
        self.scanned = self.flagged = self.executed = 0
        return "\n".join(lines)
