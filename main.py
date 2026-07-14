"""
CS2 Market Intelligence Bot — entry point.

Setup:
    pip install -r requirements.txt
    copy .env.example .env    # fill in CSFLOAT_API_KEY + DISCORD_WEBHOOK_URL
    python main.py            # dry-run by default

To enable live execution:
    Set DRY_RUN=false in .env
"""

import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path

from config import CSFLOAT_API_KEY, DRY_RUN, TOTAL_BUDGET_USD
import bot


def setup_logging() -> Path:
    Path("logs").mkdir(exist_ok=True)
    log_file = Path("logs") / f"bot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

    fmt     = "%(asctime)s | %(levelname)-8s | %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    logging.basicConfig(
        level    = logging.INFO,
        format   = fmt,
        datefmt  = datefmt,
        handlers = [
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    for quiet in ("aiohttp", "asyncio"):
        logging.getLogger(quiet).setLevel(logging.WARNING)

    return log_file


def validate() -> bool:
    ok = True
    if not CSFLOAT_API_KEY:
        logging.error("CSFLOAT_API_KEY missing from .env")
        ok = False
    return ok


if __name__ == "__main__":
    log_file = setup_logging()
    log = logging.getLogger(__name__)

    log.info("=" * 62)
    log.info("  CS2 Market Intelligence Bot")
    log.info("  Mode    : %s", "DRY RUN — no real money spent" if DRY_RUN else "⚡ LIVE")
    log.info("  Budget  : $%.2f", TOTAL_BUDGET_USD)
    log.info("  Log     : %s", log_file)
    log.info("=" * 62)

    if not DRY_RUN:
        log.warning("LIVE MODE — real money will be spent. Set DRY_RUN=true to simulate.")

    if not validate():
        sys.exit(1)

    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        log.info("Stopped by user.")
