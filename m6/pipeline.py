"""Pull the published Pipeline sheet of the M6 Deal Pipeline workbook, rate each deal, write docs/pipeline.json.

Runs with the hourly tasks job. The workbook does the underwriting (one tab per deal); this module only
reads the Pipeline tab's numbers and scores them mechanically with the rules in config.DEAL_RATING.
"""
import csv
import io
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from .fetch import _get

ET = ZoneInfo("America/New_York")

# Pipeline header (as typed in the sheet, lower-cased) -> key
COLS = {
    "deal tab": "tab", "deal id": "id", "status": "status", "address": "address", "neighborhood": "hood",
    "units": "units", "price": "price", "rehab": "rehab", "rehab / unit": "rehab_pu", "all-in": "allin_cost",
    "arv": "arv", "all-in % arv": "allin", "rent / unit": "rent", "year-1 noi": "noi", "noi ÷ arv": "yield",
    "dscr (full ltv)": "dscr", "refi loan": "loan", "binding limit": "binding", "cash left in": "cash_left",
    "year-1 cash flow": "cf", "cash-on-cash": "coc", "hurdles passed": "hurdles", "5-yr irr": "irr",
    "max offer (75% rule)": "max_offer", "max offer ÷ price": "offer_ratio", "rent needed (dscr)": "rent_needed",
    "listing url": "url", "date added": "added", "next step": "next",
}
PCT_KEYS = {"allin", "yield", "coc", "irr", "offer_ratio"}
TEXT_KEYS = {"tab", "id", "status", "address", "hood", "binding", "url", "added", "next"}


def num(v, pct=False):
    """'$225,000' / '(1.8%)' / '121.3%' / '0.98x' / '1.213' -> float (percent -> fraction). Blank/text -> None."""
    s = (v or "").strip()
    if not s or s in ("-", "—"):
        return 0.0 if s else None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    is_pct = s.endswith("%") or s.rstrip(")").endswith("%")
    s = re.sub(r"[^\d.]", "", s)
    if not s or s == ".":
        return None
    x = float(s) * (-1 if neg else 1)
    if is_pct:
        x /= 100
    elif pct and abs(x) > 3:            # a percent column exported as 121.3 rather than 1.213 / 121.3%
        x /= 100
    return x


def parse(txt):
    rows = list(csv.reader(io.StringIO(txt)))
    hi = next((i for i, r in enumerate(rows) if any(c.strip().lower() == "deal tab" for c in r)), None)
    if hi is None:
        raise RuntimeError("no 'Deal tab' header row found in the Pipeline sheet")
    head = [c.strip().lower() for c in rows[hi]]
    idx = {COLS[h]: i for i, h in enumerate(head) if h in COLS}
    deals = []
    for r in rows[hi + 1:]:
        get = lambda k: r[idx[k]].strip() if k in idx and idx[k] < len(r) else ""   # noqa: E731
        if not get("tab"):
            continue
        d = {}
        for k in idx:
            raw = get(k)
            if k in TEXT_KEYS:
                d[k] = raw
            elif k == "coc" and raw.lower().startswith("inf"):
                d[k] = float("inf")
            else:
                d[k] = num(raw, pct=k in PCT_KEYS)
        if d.get("id") == "tab not found" or not d.get("id"):
            d["error"] = "Deal tab not found: check the tab name in column A"
        deals.append(d)
    return deals


def part(v, zero, full):
    """0..1 linear score between zero and full (works for 'lower is better' when full < zero)."""
    if v is None:
        return None
    if v == float("inf"):
        return 1.0
    t = (v - zero) / (full - zero)
    return max(0.0, min(1.0, t))


def rate(d):
    if d.get("error"):
        return d
    cash_in = d.get("cash_in") or d.get("allin_cost")
    cash_back = (cash_in - d["cash_left"]) if cash_in and d.get("cash_left") is not None else None
    d["cash_back"] = cash_back                            # cash the refinance hands back for the next deal
    units, arv, price, rehab = d.get("units"), d.get("arv"), d.get("price"), d.get("rehab") or 0
    F = C.FORMULA
    buy_pct = (price + rehab) / arv if arv and price else None
    rent_pct = d["rent"] / (arv / units) if d.get("rent") and arv and units else None
    value_add = ((arv - price) / rehab if rehab else float("inf")) if arv and price else None
    if value_add is not None and d.get("rehab_pu") and d["rehab_pu"] > F["rehab_pu"]:
        value_add = 0.0                                   # over the $35K/unit rehab line fails check 3
    left = d.get("cash_left")
    formula = [
        {"label": "Price + rehab ÷ value after rehab", "value": buy_pct, "fmt": "pct", "target": "≤ 70%", "ok": buy_pct is not None and buy_pct <= F["buy_pct"]},
        {"label": "Monthly rent ÷ value per unit", "value": rent_pct, "fmt": "pct2", "target": "≥ 1.3%", "ok": rent_pct is not None and rent_pct >= F["rent_pct"]},
        {"label": "Value added per $1 of rehab", "value": None if value_add in (None, float("inf")) else value_add, "fmt": "usd2",
         "target": "≥ $1.50, ≤ $35K/unit", "ok": value_add is not None and value_add >= F["value_add"]},
        {"label": "Cash left in after the refinance", "value": left, "fmt": "usd", "target": "≤ $5K (all back)", "ok": left is not None and left <= F["refi_left"]},
    ]
    d["formula"] = formula
    d["formula_pass"] = sum(1 for f in formula if f["ok"])
    vals = {
        "buy_pct": buy_pct, "rent_pct": rent_pct, "value_add": value_add,
        "cf_pu": (d["cf"] / d["units"]) if d.get("cf") is not None and d.get("units") else None,
        "refi_net": (-d["cash_left"]) if d.get("cash_left") is not None else None,
        "dscr": d.get("dscr"), "allin": d.get("allin"), "coc": d.get("coc"), "rehab_pu": d.get("rehab_pu"),
        "recovered": (cash_back / cash_in) if cash_back is not None and cash_in else None,
        "equity_pu": (d["arv"] - d["allin_cost"]) / d["units"] if d.get("arv") and d.get("allin_cost") and d.get("units") else None,
        "market": d.get("market_score"),
    }
    parts, score, missing = [], 0.0, []
    for key, label, pts, zero, full in C.DEAL_RATING:
        s = part(vals[key], zero, full)
        if s is None:
            missing.append(label)
            s = 0.0
        score += s * pts
        parts.append({"key": key, "label": label, "pts": pts, "got": round(s * pts, 1),
                      "value": None if vals[key] in (None, float("inf")) else round(vals[key], 4)})
    capped = d.get("allin") is not None and d["allin"] > C.DEAL_ALLIN_CAP
    over_cap = bool(C.DEAL_MAX_CASH_IN) and cash_in is not None and cash_in > C.DEAL_MAX_CASH_IN
    if capped or over_cap:                              # paying more than renovated value / more cash than we have
        score = min(score, C.DEAL_CAPPED_SCORE)
    score = round(score)
    grade = next(g for cut, g in C.DEAL_GRADES if score >= cut)
    if d["formula_pass"] == 4:
        verdict = "Pursue"
    elif score >= C.DEAL_WATCH_SCORE or (d.get("offer_ratio") or 0) >= C.DEAL_WATCH_OFFER:
        verdict = "Watch"
    else:
        verdict = "Pass"
    flags = []
    if d.get("dscr") is not None and d["dscr"] < 1:
        flags.append(f"Rent doesn't cover the payment on a full ARV × LTV loan (DSCR {d['dscr']:.2f}x)")
    if d.get("rent_needed") and d.get("rent") and d["rent_needed"] > d["rent"] * 1.1:
        flags.append(f"Needs ~${d['rent_needed']:,.0f}/unit rent for the DSCR hurdle vs ${d['rent']:,.0f} modeled")
    if d.get("max_offer") and d.get("price") and d["max_offer"] < d["price"]:
        flags.append(f"Offer ≤ ${d['max_offer']:,.0f} to meet the all-in hurdle ({d['max_offer'] / d['price']:.0%} of ask)")
    if d.get("rehab_pu") and d["rehab_pu"] > C.DEAL_MAX_REHAB_PU:
        flags.append(f"Rehab ${d['rehab_pu']:,.0f}/unit is over the ${C.DEAL_MAX_REHAB_PU:,.0f} buy box")
    if "Rent" in (d.get("binding") or ""):
        flags.append("Refinance is capped by rent, not value: cash stays in the deal")
    if capped:
        flags.insert(0, f"Rating capped at {C.DEAL_CAPPED_SCORE}: all-in is {d['allin']:.0%} of ARV (over {C.DEAL_ALLIN_CAP:.0%})")
    if over_cap:
        flags.insert(0, f"Rating capped at {C.DEAL_CAPPED_SCORE}: needs ${cash_in:,.0f} cash, over the ${C.DEAL_MAX_CASH_IN:,.0f} ceiling")
    if missing:
        flags.append("Missing: " + ", ".join(missing))
    d.update(score=score, grade=grade, verdict=verdict, parts=parts, flags=flags)
    for k, v in list(d.items()):                       # JSON has no Infinity
        if v == float("inf"):
            d[k] = "Infinite"
    return d


def market_score(r):
    """Market score for the buyer rating: average of the market's Upside and Stability scores (0-100)."""
    up, stab = r.get("upside"), (r.get("pillars") or {}).get("stability")
    return round((up + stab) / 2, 1) if up is not None and stab is not None else None


def market_scores():
    try:
        data = json.load(open(os.path.join(C.DOCS, "data.json")))
    except (OSError, ValueError):
        return {}
    return {r["name"]: market_score(r) for r in data.get("rankings", [])}


def main():
    now = datetime.now(ET)
    path = os.path.join(C.DOCS, "pipeline.json")
    try:
        prev = json.load(open(path)) if os.path.exists(path) else {}
    except ValueError:
        prev = {}
    if not getattr(C, "PIPELINE_SHEET", ""):
        print("no PIPELINE_SHEET set")
        return
    scores = market_scores()
    try:
        deals = []
        for d in parse(_get(C.PIPELINE_SHEET)):
            d["market"] = "Kansas City, MO" if (d.get("hood") or "").startswith("KC ") or "Kansas City" in (d.get("address") or "") else "Indianapolis, IN"
            d["market_score"] = scores.get(d["market"])
            deals.append(rate(d))
        status = {"fresh": True, "error": None, "n": len(deals)}
    except Exception as e:  # noqa: BLE001 - keep the last good copy so deals don't vanish
        deals = prev.get("deals", [])
        status = {"fresh": False, "error": str(e)[:200], "n": len(deals)}
    rubric = [{"label": l, "pts": p, "zero": z, "full": f} for _, l, p, z, f in C.DEAL_RATING]
    out = {"updated": now.isoformat(timespec="minutes"), "deals": deals, "status": status, "rubric": rubric,
           "grades": C.DEAL_GRADES, "green": C.DEAL_GREEN_SCORE, "cap": {"allin": C.DEAL_ALLIN_CAP, "score": C.DEAL_CAPPED_SCORE, "cash": C.DEAL_MAX_CASH_IN}, "watch": {"score": C.DEAL_WATCH_SCORE, "offer": C.DEAL_WATCH_OFFER}}
    if prev and all(prev.get(k) == out[k] for k in ("deals", "status", "rubric", "grades", "green", "watch")):
        print("no change")
        return
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, path)
    print(f"{len(deals)} deals | fresh={status['fresh']}")


if __name__ == "__main__":
    main()
