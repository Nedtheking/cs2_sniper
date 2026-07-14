"""
Standalone connectivity / auth diagnostic.

Run this on the machine that actually has internet (your PC), NOT inside any
sandbox:

    cd D:\\MARKETSCAN\\cs2_sniper
    python diagnose.py

It hits each data source once and prints the exact HTTP status, the headers
that matter (Retry-After, cf-ray, Server), and a snippet of the body. For
CSFloat it deliberately tries the request BOTH with and without a browser
User-Agent so you can see, with your own eyes, whether the User-Agent is what
gets you past Cloudflare's 429.

Nothing here spends money or places a bid. It is read-only.
"""

import asyncio
import json

import aiohttp

from config import CSFLOAT_API_KEY, CSFLOAT_USER_AGENT

CSFLOAT = "https://csfloat.com/api/v1/listings?sort_by=most_recent&limit=5"
SKINPORT = "https://api.skinport.com/v1/items?app_id=730&currency=USD"
DMARKET = ("https://api.dmarket.com/exchange/v1/market/items"
           "?gameId=a8db&currency=USD&title=AK-47%20%7C%20Redline%20%28Field-Tested%29"
           "&limit=1&orderBy=price&orderDir=asc")

LINE = "-" * 70


def _show(label, status, headers, body):
    print(LINE)
    print(f"{label}")
    print(f"  HTTP status : {status}")
    print(f"  Server      : {headers.get('Server', '-')}")
    print(f"  cf-ray      : {headers.get('cf-ray', headers.get('CF-RAY', '-'))}")
    print(f"  Retry-After : {headers.get('Retry-After', '-')}")
    snippet = (body or "")[:300].replace("\n", " ")
    print(f"  Body[:300]  : {snippet}")


async def _get(session, url, headers, label):
    try:
        async with session.get(url, headers=headers,
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            body = await r.text()
            _show(label, r.status, r.headers, body)
            return r.status, body
    except Exception as exc:
        print(LINE)
        print(f"{label}\n  ERROR: {exc!r}")
        return None, ""


async def main():
    print("=" * 70)
    print("  CS2 Sniper — connectivity diagnostic")
    print(f"  CSFloat key loaded: {'yes (%d chars)' % len(CSFLOAT_API_KEY) if CSFLOAT_API_KEY else 'NO — check .env'}")
    print("=" * 70)

    async with aiohttp.ClientSession() as s:

        # 1) CSFloat WITHOUT a browser User-Agent (this is what the old code did)
        bare = {"Authorization": CSFLOAT_API_KEY, "Accept": "application/json"}
        st_bare, _ = await _get(s, CSFLOAT, bare,
                                "CSFloat  [NO User-Agent — old behaviour]")

        # small gap so a 429 from the first call doesn't taint the second
        await asyncio.sleep(3)

        # 2) CSFloat WITH the browser User-Agent (the fix)
        full = {
            "Authorization": CSFLOAT_API_KEY,
            "User-Agent": CSFLOAT_USER_AGENT,
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        }
        st_full, body_full = await _get(s, CSFLOAT, full,
                                        "CSFloat  [WITH browser User-Agent — new behaviour]")
        if st_full == 200:
            try:
                data = json.loads(body_full)
                rows = data.get("data", data) if isinstance(data, dict) else data
                print(f"  Parsed OK   : {len(rows)} listings returned.")
            except Exception as exc:
                print(f"  Parse note  : got 200 but JSON parse failed: {exc}")

        # 3) Skinport (no auth)
        await _get(s, SKINPORT, {"Accept-Encoding": "br", "Accept": "application/json"},
                   "Skinport [bulk price cache]")

        # 4) DMarket (no auth)
        await _get(s, DMARKET, {"Accept": "application/json"},
                   "DMarket  [single item lookup]")

    print(LINE)
    print("VERDICT:")
    if st_full == 200:
        print("  ✅ CSFloat works WITH the browser User-Agent. The bot is fixed.")
        if st_bare != 200:
            print(f"     (Confirmed: without the User-Agent you got HTTP {st_bare} — that was the bug.)")
    elif st_full in (401, 403) and not CSFLOAT_API_KEY:
        print("  ❌ No API key loaded. Put a valid CSFLOAT_API_KEY in .env.")
    elif st_full in (401, 403):
        print("  ❌ Key rejected (401/403). Regenerate at csfloat.com → Profile → Developer.")
    elif st_full == 429:
        print("  ⚠️  Still 429 even with a real User-Agent. Your IP/key is in a genuine")
        print("     cooldown — wait ~10 min and rerun. If it never clears, the key is")
        print("     flagged; regenerate it.")
    else:
        print(f"  ⚠️  CSFloat returned HTTP {st_full}. See the body snippet above.")
    print(LINE)


if __name__ == "__main__":
    asyncio.run(main())
