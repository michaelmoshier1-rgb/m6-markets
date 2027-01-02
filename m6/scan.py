"""Daily deal scan: our focus markets + fourplex-fit markets -> RentCast listings -> M6 underwriting model -> buyer rating.

Runs after the market update (m6.run) in the daily job and writes docs/scan.json for the Underwriting tab.
Stays inside RentCast's free plan: at most SCAN_DAILY_CALLS searches a day and SCAN_MONTHLY_CAP a month
(counted in data/scan_state.json), so each market's listings refresh about once a week and are re-rated daily.

These are SCREENING estimates, built from free data:
- listings: RentCast /listings/sale, $400K-$600K multi-family, kept only when the building fits 4 units
- rent per unit: HUD FY2026 Small Area FMR for the listing's ZIP and bedroom count x SAFMR_TO_RENT
- ARV per unit: median asking $/unit of the market's listings (ZIP when it has enough) x ARV_LIST_TO_SALE
- units: the feed has no unit count, so a fourplex is counted only when sq ft (3,600+), baths and beds fit 4 units
- rehab: medium scope (heavy for foreclosures/short sales)
Promising deals go into the Deal Pipeline workbook for real comps and underwriting.
"""
import io
import json
import os
import statistics
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config as C
from .fetch import _get
from .pipeline import market_score, rate
from .underwrite import SCOPES, rehab_budget, underwrite

ET = ZoneInfo("America/New_York")
STATE = os.path.join(C.DATA, "scan_state.json")
SAFMR_CACHE = os.path.join(C.DATA, "raw", "safmr.json")
API = "https://api.rentcast.io/v1/listings/sale"


# ---- markets ---------------------------------------------------------------------------------
def pick_markets(data):
    ranks = data.get("rankings", [])
    by_name = {r["name"]: r for r in ranks}
    out = [by_name[n] if n in by_name else {"name": n, "rank": None, "quadrant": "", "m": {}} for n in C.SCAN_ALWAYS]
    fit = [r for r in ranks if r["name"] not in C.SCAN_ALWAYS and r.get("quadrant") != "Lagging"
           and (r.get("m") or {}).get("rent", 0) >= C.SCAN_FIT_MIN_RENT and (r["m"].get("value") or 0) > 0
           and (r["m"].get("pop_5y") or 0) >= C.SCAN_FIT_MIN_POP5]
    fit.sort(key=lambda r: -r["m"]["rent"] / r["m"]["value"])          # fourplex fit: highest rent / value first
    return out + fit[:C.SCAN_TOP_BUYZONE]


# ---- RentCast ----------------------------------------------------------------------------------
def search(city, state, key):
    q = {"city": city, "state": state, "propertyType": "Multi-Family", "status": "Active",
         "price": f"{C.SCAN_MIN_PRICE}:{C.SCAN_MAX_PRICE}", "limit": 500}
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q, safe=":|"),
                                 headers={"X-Api-Key": key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


KEEP = ("id", "formattedAddress", "addressLine1", "city", "state", "zipCode", "county", "bedrooms", "bathrooms",
        "squareFootage", "yearBuilt", "price", "listingType", "listedDate", "daysOnMarket", "mlsNumber", "latitude", "longitude")


def slim(x):
    d = {k: x.get(k) for k in KEEP}
    ag, of = x.get("listingAgent") or {}, x.get("listingOffice") or {}
    d["agent"] = ", ".join(v for v in (ag.get("name"), ag.get("phone"), of.get("name")) if v)
    return d


# ---- HUD Small Area FMR ------------------------------------------------------------------------
def safmr(zips):
    """{zip: {1: rent, 2: rent, 3: rent, 4: rent}} from HUD's FY SAFMR file (cached; downloads once a year)."""
    cache = {}
    if os.path.exists(SAFMR_CACHE):
        try:
            cache = json.load(open(SAFMR_CACHE))
        except ValueError:
            cache = {}
    if cache.get("year") != C.SAFMR_YEAR or any(z not in cache.get("zips", {}) for z in zips if z) and not cache.get("complete"):
        import openpyxl                                    # installed by the workflow
        raw, tried = None, []
        for url in C.SAFMR_URLS:                           # HUD sometimes answers with a web page instead of the file
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
                                                           "Accept": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    body, ctype = r.read(), r.headers.get("Content-Type", "")
                if body[:2] == b"PK":                      # a real .xlsx is a zip
                    raw = body
                    break
                tried.append(f"{url.rsplit('/', 1)[-1]}: got {ctype or 'non-xlsx'} ({len(body):,} bytes)")
            except Exception as e:  # noqa: BLE001
                tried.append(f"{url.rsplit('/', 1)[-1]}: {str(e)[:80]}")
        if raw is None:
            raise RuntimeError("download failed: " + "; ".join(tried))
        ws = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        rows = ws.iter_rows(values_only=True)
        head = None
        for row in rows:
            cells = [str(c or "").strip().lower() for c in row]
            if any("zip" in c for c in cells) and any("safmr" in c and "1br" in c.replace(" ", "") for c in cells):
                head = cells
                break
        if head is None:
            raise RuntimeError("SAFMR file: header row not found")
        zc = next(i for i, c in enumerate(head) if "zip" in c)
        bc = {b: next(i for i, c in enumerate(head) if "safmr" in c and f"{b}br" in c.replace(" ", "") and "payment" not in c and "%" not in c)
              for b in (1, 2, 3, 4)}
        allz = {}
        for row in rows:
            z = str(row[zc] or "").strip().zfill(5)
            if len(z) == 5 and z.isdigit():
                try:
                    allz[z] = {b: float(row[i]) for b, i in bc.items() if row[i] not in (None, "")}
                except (TypeError, ValueError):
                    continue
        cache = {"year": C.SAFMR_YEAR, "complete": True, "zips": allz}
        os.makedirs(os.path.dirname(SAFMR_CACHE), exist_ok=True)
        with open(SAFMR_CACHE, "w") as f:
            json.dump(cache, f, separators=(",", ":"))
    return {z: {int(k): v for k, v in r.items()} for z, r in cache.get("zips", {}).items() if z in set(zips)}


# ---- unit count ------------------------------------------------------------------------------
def unit_guess(x):
    """(units, note). Confirmed overrides first; otherwise 2 unless sq ft, baths and beds all support 3 or 4."""
    addr = x.get("formattedAddress") or ""
    if addr in C.SCAN_UNITS_OVERRIDE:
        return C.SCAN_UNITS_OVERRIDE[addr], f"{C.SCAN_UNITS_OVERRIDE[addr]} units (confirmed)"
    baths, beds, sqft = x.get("bathrooms") or 0, x.get("bedrooms") or 0, x.get("squareFootage") or 0
    units = 2
    for n in (4, 3):
        if sqft >= n * C.SCAN_SQFT_PER_UNIT and baths >= n and beds >= n:
            units = n
            break
    if units == 2:
        why = "duplex assumed" + (f" ({sqft:,} sq ft is too small for more)" if sqft and baths >= 3 else
                                  " (no sq ft in feed)" if not sqft and baths >= 3 else "")
    else:
        why = f"{units} units estimated from {sqft:,} sq ft, {baths:g} baths, {beds} beds"
    return units, why + "; confirm on the listing"


# ---- one listing -> model inputs -> results ------------------------------------------------------
def to_deal(x, market, rents, arv_pu, tax_rate):
    baths, beds = x.get("bathrooms") or 0, x.get("bedrooms") or 0
    units, unit_note = unit_guess(x)
    bpu = max(1, min(4, round(beds / units))) if beds else 2
    z = (x.get("zipCode") or "")[:5]
    hud = rents.get(z, {}).get(bpu) or market["hud_fallback"].get(bpu)
    if not arv_pu:
        return None
    if hud:
        rent = round(hud * C.SAFMR_TO_RENT)
        rent_note = f"{bpu}BR units: rent = HUD FY{C.SAFMR_YEAR} SAFMR ${hud:,.0f} x {C.SAFMR_TO_RENT:.2f} for ZIP {z}"
    elif market.get("zori"):
        rent = round(market["zori"] * C.ZORI_TO_2BR * C.BED_FACTOR[bpu])
        rent_note = (f"{bpu}BR units: rent = {market['name']} Zillow rent index ${market['zori']:,.0f} x {C.ZORI_TO_2BR:.2f}"
                     f" x {C.BED_FACTOR[bpu]:.2f} (HUD ZIP rents unavailable)")
    else:
        return None
    arv = round(arv_pu * units, -3)
    distress = x.get("listingType") in ("Foreclosure", "Short Sale")
    scope = "heavy" if distress else "medium"
    year = x.get("yearBuilt") or 1920
    rehab = rehab_budget(SCOPES[scope], units, year)
    hold = C.SCAN_HOLD_PER_UNIT * units
    ins = C.SCAN_INSURANCE_PER_UNIT.get(x.get("state"), C.SCAN_INSURANCE_PER_UNIT["default"]) * units
    price = x["price"]
    r = underwrite(units, price, arv, rent, rehab, hold, tax_rate=tax_rate, insurance=ins)
    addr = x.get("formattedAddress") or x.get("addressLine1") or ""
    d = {
        "tab": "S-" + str(x.get("id")), "id": "", "status": "", "source": "scan", "market": market["name"],
        "address": addr, "hood": market["name"], "url": "https://www.zillow.com/homes/" + urllib.parse.quote(addr) + "_rb/",
        "added": (x.get("listedDate") or "")[:10], "dom": x.get("daysOnMarket"), "listing_type": x.get("listingType") or "Standard",
        "agent": x.get("agent", ""), "mls": x.get("mlsNumber") or "", "beds": beds, "baths": baths, "sqft": x.get("squareFootage"),
        "year": x.get("yearBuilt"), "scope": scope, "tax_rate": tax_rate, "insurance": ins, "lat": x.get("latitude"), "lon": x.get("longitude"),
        "next": "Screening estimate. If it looks good, add it to the Deal Pipeline workbook for real comps and underwriting.",
        "assumptions": [
            unit_note[0].upper() + unit_note[1:],
            rent_note,
            f"ARV ${arv_pu:,.0f}/unit = median asking $/unit in {market['arv_area'].get(z, market['name'])} x {C.ARV_LIST_TO_SALE:.2f}",
            f"{scope.title()} rehab scope" + (" (foreclosure/short sale)" if distress else " (condition not in feed)"),
            f"Taxes {tax_rate:.2%} of value · insurance ${ins:,.0f}/yr · holding ${hold:,.0f}/mo (vacant assumed)",
        ],
    }
    d.update({k: v for k, v in r.items() if k not in ("checks", "cf5", "egi", "opex")})
    d["market_score"] = market.get("score")
    d["checks"] = r["checks"]
    return rate(d)


def market_inputs(m, listings, rents):
    ppu_all, ppu_zip = [], {}
    for x in listings:
        u = unit_guess(x)[0]
        if x.get("price"):
            ppu_all.append(x["price"] / u)
            ppu_zip.setdefault((x.get("zipCode") or "")[:5], []).append(x["price"] / u)
    arv_market = statistics.median(ppu_all) * C.ARV_LIST_TO_SALE if ppu_all else None
    arv_zip = {z: statistics.median(v) * C.ARV_LIST_TO_SALE for z, v in ppu_zip.items() if len(v) >= C.ARV_MIN_ZIP_LISTINGS}
    fb = {}
    for b in (1, 2, 3, 4):
        vals = [r[b] for r in rents.values() if r.get(b)]
        if vals:
            fb[b] = statistics.median(vals)
    name = m["name"]
    tax = C.SCAN_TAX_OVERRIDE.get(name)
    if tax is None:
        t = (m.get("m") or {}).get("tax_rate") or 0.012
        tax = max(C.SCAN_TAX_MIN, min(C.SCAN_TAX_MAX, t * C.SCAN_TAX_RENTAL_MULT))
    return {"name": name, "zori": (m.get("m") or {}).get("rent"), "score": market_score(m) if m.get("upside") is not None else None, "arv_market": arv_market, "arv_zip": arv_zip, "hud_fallback": fb, "tax": tax,
            "arv_area": {z: f"ZIP {z}" for z in arv_zip}}


def main():
    now = datetime.now(ET)
    today = now.date().isoformat()
    # Jan 2: count calls by RentCast's billing period (the 4th to the 4th), not the calendar month, so we never go over
    pm = now if now.day >= C.SCAN_PERIOD_START_DAY else (now.replace(day=1) - timedelta(days=1))
    month = pm.strftime("%Y-%m")
    key = os.environ.get("RENTCAST_API_KEY", "")
    try:
        st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    except ValueError:
        st = {}
    if st.get("month") != month:
        st["month"], st["calls"] = month, 0
    st.setdefault("markets", {})
    data = json.load(open(os.path.join(C.DOCS, "data.json")))
    markets = pick_markets(data)
    errors = []

    # refresh the stalest markets, within the daily and monthly call budget
    def age(m):
        r = st["markets"].get(m["name"], {}).get("refreshed")
        return (date.fromisoformat(today) - date.fromisoformat(r)).days if r else 10 ** 6
    due = sorted([m for m in markets if age(m) >= C.SCAN_REFRESH_DAYS], key=age, reverse=True)
    made = 0
    for m in due:
        if not C.SCAN_ENABLED:
            break
        if os.path.exists(os.path.join(C.DATA, "rentcast_stop")):   # Jan 2: stop file = no calls until the date inside it
            try:
                if today < open(os.path.join(C.DATA, "rentcast_stop")).read().strip():
                    break
            except OSError:
                break
        if not key:
            errors.append("RENTCAST_API_KEY secret is not set")
            break
        if made >= C.SCAN_DAILY_CALLS or st["calls"] >= C.SCAN_MONTHLY_CAP:
            break
        city, state = [s.strip() for s in m["name"].rsplit(",", 1)]
        city = city.split("-")[0].strip()
        try:
            st["calls"] += 1
            made += 1
            res = search(city, state, key)
            listings = [slim(x) for x in res if x.get("price") and x.get("listingType") != "New Construction"]
            st["markets"][m["name"]] = {"refreshed": today, "listings": listings}
        except Exception as e:  # noqa: BLE001 - keep the market's last listings
            errors.append(f"{m['name']}: {str(e)[:150]}")

    # underwrite every cached listing for today's markets
    allzips = {(x.get("zipCode") or "")[:5] for m in markets for x in st["markets"].get(m["name"], {}).get("listings", [])}
    try:
        rents = safmr(allzips)
    except Exception as e:  # noqa: BLE001
        rents = {}
        errors.append(f"HUD SAFMR: {str(e)[:150]}")
    deals, mk_out, focus = [], [], []
    for m in markets:
        cached = st["markets"].get(m["name"], {})
        ls = cached.get("listings", [])
        mi = market_inputs(m, ls, {z: r for z, r in rents.items() if any((x.get("zipCode") or "")[:5] == z for x in ls)})
        got = []
        for x in ls:
            if not (C.SCAN_MIN_PRICE <= (x.get("price") or 0) <= C.SCAN_MAX_PRICE) or unit_guess(x)[0] < C.SCAN_MIN_UNITS:
                continue                          # Dec 31: $400K-$600K fourplexes only (older cached listings filtered too)
            z = (x.get("zipCode") or "")[:5]
            d = to_deal(x, mi, rents, mi["arv_zip"].get(z, mi["arv_market"]), mi["tax"])
            if d:
                got.append(d)
        got.sort(key=lambda d: -d["score"])
        deals += got[:C.SCAN_PER_MARKET]
        if m["name"] in C.SCAN_ALWAYS:          # focus markets: keep every rated listing for the Neighborhoods tab
            focus += got
        mk_out.append({"name": m["name"], "rank": m.get("rank"), "quadrant": m.get("quadrant"), "always": m["name"] in C.SCAN_ALWAYS,
                       "refreshed": cached.get("refreshed"), "found": len(ls), "shown": min(len(got), C.SCAN_PER_MARKET),
                       "arv_pu": round(mi["arv_market"]) if mi["arv_market"] else None, "tax": mi["tax"], "score": mi["score"]})
    out = {"updated": now.isoformat(timespec="minutes"), "markets": mk_out, "deals": deals, "green": C.DEAL_GREEN_SCORE,
           "budget": {"month": month, "calls": st["calls"], "cap": C.SCAN_MONTHLY_CAP, "today": made},
           "errors": errors, "method": __doc__.split("These are SCREENING estimates, built from free data:")[1].strip()}
    os.makedirs(C.DATA, exist_ok=True)
    keep = {m["name"] for m in markets}
    st["markets"] = {k: v for k, v in st["markets"].items() if k in keep}
    with open(STATE, "w") as f:
        json.dump(st, f, separators=(",", ":"))
    with open(os.path.join(C.DOCS, "scan.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(C.DOCS, "scan_all.json"), "w") as f:     # every rated listing in the focus markets (Neighborhoods tab)
        json.dump({"updated": out["updated"], "deals": focus}, f, separators=(",", ":"))
    print(f"{len(deals)} deals in {len(mk_out)} markets | calls {st['calls']}/{C.SCAN_MONTHLY_CAP} ({made} today) | errors {errors}")


if __name__ == "__main__":
    main()
