"""Neighborhoods tab: Notion Neighborhoods database + properties inside each neighborhood -> docs/hoods.json.

Runs hourly with the tasks job (so Notion edits show within the hour) and again right after the daily deal scan.
- Neighborhoods, grades, status (Target / Watch / Cut ...), stats and notes come from the Notion Neighborhoods database.
- Street View notes, score and photos: "Street View notes"/"Street View score" in Notion; photos in docs/photos_<market>.json.
- Properties (shown on the Deal Pipeline tab's Neighborhood filter) come from the daily scan (docs/scan_all.json: every rated listing in our focus markets) and from our
  Deal Pipeline (docs/pipeline.json). A listing belongs to a neighborhood when its census tract is one of the
  neighborhood's "Census tracts" in Notion. Tracts come from the free Census geocoder and are cached in data/tracts.json.
"""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from .contacts import _query, _value

ET = ZoneInfo("America/New_York")
CACHE = os.path.join(C.DATA, "tracts.json")
GEO = "https://geocoding.geo.census.gov/geocoder/geographies/"
GEO_Q = "&benchmark=Public_AR_Current&vintage=Current_Current&layers=Census%20Tracts&format=json"
STATUS_ORDER = ["Target", "Watch", "Watch – flood", "Backup market", "Candidate", "Cut", "Dropped"]


def norm_tract(t):
    """'3580' / '3580.00' / '0540.17' / '540.17' -> '3580' / '540.17'."""
    t = str(t or "").strip()
    if not re.match(r"^\d+(\.\d+)?$", t):
        return ""
    whole, _, frac = t.partition(".")
    whole = whole.lstrip("0") or "0"
    frac = frac.rstrip("0")
    return whole + ("." + frac.ljust(2, "0") if frac else "")


def _geo(url):
    req = urllib.request.Request(url, headers={"User-Agent": "m6-markets/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        js = json.loads(r.read())
    res = js.get("result") or {}
    geos = res.get("geographies") or (res.get("addressMatches") or [{}])[0].get("geographies") or {}
    t = (geos.get("Census Tracts") or [{}])[0]
    if not t:
        return None
    return {"state": t.get("STATE", ""), "county": t.get("COUNTY", ""), "tract": norm_tract(t.get("BASENAME") or t.get("NAME", "").replace("Census Tract ", ""))}


def tract_of(deal, cache, budget):
    """Census tract for a deal: by coordinates when we have them, else by address. Cached; at most `budget[0]` lookups a run."""
    lat, lon = deal.get("lat"), deal.get("lon")
    addr = str(deal.get("address") or "").split(":")[0].strip()
    key = f"{float(lat):.5f},{float(lon):.5f}" if lat and lon else "a:" + addr.lower()
    if key in cache:
        return cache[key]
    if budget[0] <= 0 or (key.startswith("a:") and not addr):
        return None
    budget[0] -= 1
    try:
        if key.startswith("a:"):
            hit = _geo(GEO + "onelineaddress?address=" + urllib.parse.quote(addr) + GEO_Q)
        else:
            hit = _geo(GEO + f"coordinates?x={float(lon)}&y={float(lat)}" + GEO_Q)
    except Exception:  # noqa: BLE001 - try again next run
        return None
    cache[key] = hit                     # None (no match) is cached too, so a bad address isn't retried every hour
    return hit


def load_hoods():
    rows = _query(C.NOTION_HOODS_DB, C.NOTION_TOKEN)
    out = []
    for r in rows:
        p = {k: _value(v) for k, v in (r.get("properties") or {}).items()}
        name = p.get("Name", "")
        mk = next((m for m in C.HOOD_MARKETS if m["notion"] in [x.strip() for x in p.get("Market", "").split(",")]), None)
        if not name or not mk:
            continue
        num = lambda k: float(p[k]) if p.get(k) not in (None, "") else None   # noqa: E731
        own = num("Owner-occupied %")
        if own is None and num("Owner Occupancy") is not None:
            own = num("Owner Occupancy") * 100
        out.append({
            "market": mk["key"], "name": re.sub(r"^" + re.escape(mk["notion"]) + r"\s*[–-]\s*", "", name), "notion_name": name,
            "grade": p.get("Class A–D") or p.get("Class") or "", "status": p.get("Status") or "Candidate",
            "tracts": [norm_tract(t) for t in re.split(r"[,;/\s]+", p.get("Census tracts", "")) if norm_tract(t)],
            "own": own, "rent": num("Median Rent"), "value": num("Median home value"), "u24": num("Units in 2–4 unit buildings"),
            "share24": num("2–4 unit share %"), "points": num("Screen points (of 5)"), "vacancy": num("Rental vacancy %"),
            "crime": p.get("Crime notes") or "", "notes": p.get("Notes", ""),
            "sv_notes": p.get("Street View notes") or p.get("Crime/Street Notes") or "", "sv_score": num("Street View score"),
            "url": r.get("url", ""), "edited": (r.get("last_edited_time") or "")[:10]})
    return out


def grade_rank(g):
    g = (g or "").replace("-", "−").strip()
    return C.GRADE_ORDER.index(g) if g in C.GRADE_ORDER else len(C.GRADE_ORDER)


def build(hoods, scan_deals, pipe_deals, cache, budget):
    by_tract = {}
    for h in hoods:
        st = next(m["state"] for m in C.HOOD_MARKETS if m["key"] == h["market"])
        for t in h["tracts"]:
            by_tract[(st, t)] = h
    by_name = {(h["market"], h["name"].lower()): h for h in hoods}
    by_name.update({(h["market"], h["notion_name"].lower()): h for h in hoods})
    deals, seen = [], set()
    street = lambda a: re.sub(r"[^a-z0-9]", "", str(a or "").split(":")[0].split(",")[0].lower())   # noqa: E731
    for d in pipe_deals:                       # ours first: a property in our pipeline shows once, as ours
        mk = next((m for m in C.HOOD_MARKETS if m["scan"] == d.get("market")), None)
        h = None
        for m in ([mk] if mk else C.HOOD_MARKETS):
            h = by_name.get((m["key"], str(d.get("hood") or "").lower()))
            if h:
                break
        if not h:
            g = tract_of(d, cache, budget)
            h = by_tract.get((g["state"], g["tract"])) if g else None
        if h:
            seen.add(street(d.get("address")))
            deals.append(dict(d, source="pipeline", market=next(m["scan"] for m in C.HOOD_MARKETS if m["key"] == h["market"]),
                              hood_key=h["market"] + "|" + h["name"], hood=h["name"]))
    unmatched = {}
    for d in scan_deals:
        if street(d.get("address")) in seen:
            continue
        g = tract_of(d, cache, budget)
        h = by_tract.get((g["state"], g["tract"])) if g else None
        if h:
            deals.append(dict(d, hood_key=h["market"] + "|" + h["name"], hood=h["name"], tract=g["tract"]))
        else:
            unmatched[d.get("market")] = unmatched.get(d.get("market"), 0) + 1
    deals.sort(key=lambda d: -(d.get("score") or -1))
    for h in hoods:
        k = h["market"] + "|" + h["name"]
        h["key"] = k
        h["n"] = sum(1 for d in deals if d["hood_key"] == k)
    photos = {}
    for m in C.HOOD_MARKETS:                   # Street View photos live in docs/photos_<market>.json (keyed by the Notion name)
        f = os.path.join(C.DOCS, "photos_" + m["key"].lower().replace(" ", "_") + ".json")
        try:
            photos[m["key"]] = json.load(open(f)).get("photos", {}) if os.path.exists(f) else {}
        except ValueError:
            photos[m["key"]] = {}
    for h in hoods:
        h["photos"] = len(photos.get(h["market"], {}).get(h["notion_name"], []))
    hoods.sort(key=lambda h: (h["market"], grade_rank(h["grade"]), STATUS_ORDER.index(h["status"]) if h["status"] in STATUS_ORDER else 9, -(h["points"] or 0)))
    return deals, unmatched


def main():
    path = os.path.join(C.DOCS, "hoods.json")
    now = datetime.now(ET)
    try:
        cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    except ValueError:
        cache = {}
    load = lambda f, k: (json.load(open(os.path.join(C.DOCS, f))) if os.path.exists(os.path.join(C.DOCS, f)) else {}).get(k, [])   # noqa: E731
    try:
        if not (C.NOTION_TOKEN and C.NOTION_HOODS_DB):
            raise RuntimeError("NOTION_TOKEN secret not set")
        hoods = load_hoods()
        if not hoods:
            raise RuntimeError("no neighborhoods found for " + ", ".join(m["notion"] for m in C.HOOD_MARKETS))
        scan = load("scan_all.json", "deals") or load("scan.json", "deals")
        scan_mk = {m["scan"] for m in C.HOOD_MARKETS}
        scan = [d for d in scan if d.get("market") in scan_mk]
        budget = [C.HOOD_GEOCODE_PER_RUN]
        deals, unmatched = build(hoods, scan, load("pipeline.json", "deals"), cache, budget)
        scanned = {}
        for d in scan:
            scanned[d.get("market")] = scanned.get(d.get("market"), 0) + 1
        mks = [{"key": m["key"], "scan": m["scan"], "role": m.get("role", ""), "scanned": scanned.get(m["scan"], 0),
                "in_hoods": sum(1 for d in deals if d["market"] == m["scan"]),
                "targets": sum(1 for h in hoods if h["market"] == m["key"] and h["status"] == "Target")} for m in C.HOOD_MARKETS]
        pending = sum(1 for d in scan if not ((f"{float(d['lat']):.5f},{float(d['lon']):.5f}" if d.get("lat") and d.get("lon") else "a:" + str(d.get("address") or "").split(":")[0].strip().lower()) in cache))
        doc = {"updated": now.isoformat(timespec="minutes"), "markets": mks, "hoods": hoods, "deals": deals,
               "green": C.DEAL_GREEN_SCORE, "pending_geocode": pending, "error": None}
    except Exception as e:  # noqa: BLE001 - keep the last good data on the page
        old = json.load(open(path)) if os.path.exists(path) else {"markets": [], "hoods": [], "deals": []}
        doc = dict(old, error=str(e)[:200])
    os.makedirs(C.DATA, exist_ok=True)
    with open(CACHE, "w") as f:
        json.dump(cache, f, separators=(",", ":"), sort_keys=True)
    if os.path.exists(path):
        try:
            old = json.load(open(path))
            if all(old.get(k) == doc.get(k) for k in ("markets", "hoods", "deals", "error", "pending_geocode")):
                print("hoods: no change")
                return
        except ValueError:
            pass
    with open(path + ".tmp", "w") as f:
        json.dump(doc, f, indent=1)
    os.replace(path + ".tmp", path)
    print(f"hoods: {len(doc.get('hoods', []))} neighborhoods, {len(doc.get('deals', []))} properties | error: {doc.get('error')}")


if __name__ == "__main__":
    main()
