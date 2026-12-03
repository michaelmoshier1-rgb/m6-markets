"""Daily run: pull data, scan every metro for signals, rank them, score the watchlist, write docs/data.json."""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from . import fetch, pillars, signals

ET = ZoneInfo("America/New_York")
HIST = os.path.join(C.DATA, "history.json")
SEEN = os.path.join(C.DATA, "signals_seen.json")


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def buy_gauge(full, now, lookback):
    """Daily 0-100 score of how favorable rates, rents and costs are for buying today (see config.BUY_WEIGHTS)."""
    import bisect
    from datetime import date, timedelta
    good = {r["id"]: r["good"] for r in C.RATES}
    label = {r["id"]: r["label"] for r in C.RATES}
    ser = {k: sorted(v) for k, v in full.items() if v and k in C.BUY_WEIGHTS}
    start = date(now.year - 3, now.month, 1)
    days, d = [], start
    while d <= now.date():
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    dts = {k: [p[0] for p in pts] for k, pts in ser.items()}
    out, comp = [], {}
    for day in days:
        tot = wsum = 0.0
        for k, pts in ser.items():
            lb = f"{int(day[:4]) - lookback.get(k, 10)}{day[4:]}"
            dates = dts[k]
            i = bisect.bisect_right(dates, day) - 1
            if i < 0:
                continue
            v = pts[i][1]
            j = bisect.bisect_left(dates, lb)
            hist = sorted(p[1] for p in pts[j:i + 1])
            if len(hist) < 8:
                continue
            pct = 100 * (bisect.bisect_left(hist, v) + bisect.bisect_right(hist, v)) / 2 / len(hist)
            sc = pct if good[k] == "up" else 100 - pct if good[k] == "down" else pct
            w = C.BUY_WEIGHTS[k]
            tot += w * sc
            wsum += w
            if day == days[-1]:
                comp[k] = {"id": k, "label": label[k], "score": round(sc), "value": v, "asof": pts[i][0], "w": w}
        if wsum >= 50:
            out.append([day, round(tot / wsum, 1)])
    return {"points": out, "parts": sorted(comp.values(), key=lambda c: -c["w"])}


def main():
    now = datetime.now(ET)
    today = now.strftime("%Y-%m-%d")
    z, s1 = fetch.zillow()
    b, s2 = fetch.bls()
    years, ind, latest, s3 = fetch.acs()
    rates, s4, full = [], {}, {}
    for spec in C.RATES:
        pts, st = fetch.fred(spec["id"])
        s4.update({"fred_" + spec["id"].lower(): st["fred_rate"]})
        if spec["kind"] == "yoy":
            d = {dt[:7]: v for dt, v in pts}          # monthly index: match the same month a year earlier
            yo = []
            for dt, v in pts:
                prev = d.get(f"{int(dt[:4]) - 1}{dt[4:7]}")
                if prev:
                    yo.append((dt, round((v / prev - 1) * 100, 3)))
            pts = yo
        full[spec["id"]] = pts
        cut = f"{int(now.strftime('%Y')) - 3}{now.strftime('-%m-%d')}"
        rates.append(dict({k: v for k, v in spec.items()}, points=[p for p in pts if p[0] >= cut]))
    gauge = {"default": "mix", "lookback": C.BUY_LOOKBACK, "views": {}}
    for v in C.BUY_VIEWS:
        lk = C.BUY_LOOKBACK if v == "mix" else {k: v for k in C.BUY_WEIGHTS}
        gauge["views"][str(v)] = buy_gauge(full, now, lk)
    xy, s5 = fetch.coords()
    status = {k: {"fresh": f, "error": e} for st in (s1, s2, s3, s4, s5) for k, (f, e) in st.items()}

    rows, n = pillars.scan(z, b, years, ind, latest)
    for r in rows.values():
        r["ll"] = xy.get(fetch.mkey(r["name"]))

    # first date each signal was seen on this board (so "new" means new to us, not just new this month)
    seen = load(SEEN, {})
    live = set()
    for r in rows.values():
        for s in r["signals"]:
            key = f"{r['name']}|{s['id']}"
            live.add(key)
            seen.setdefault(key, today)
            s["since"] = seen[key]
    seen = {k: v for k, v in seen.items() if k in live}
    save(SEEN, seen)

    watch = []
    for w in C.WATCHLIST:
        r = rows.get(w["zillow"])
        watch.append(dict({k: v for k, v in r.items() if k != "hist"}, key=w["key"], short=w["name"]) if r
                     else {"key": w["key"], "short": w["name"], "name": w["zillow"], "missing": True})

    hist = [h for h in load(HIST, []) if h["d"] != today]
    hist.append({"d": today, "o": {w["key"]: w.get("overall") for w in watch}, "r": {w["key"]: w.get("rank") for w in watch}})
    hist = hist[-C.HISTORY_DAYS:]
    save(HIST, hist)

    ranked = sorted([r for r in rows.values() if r.get("rank")], key=lambda r: r["rank"])
    screened = sorted([r for r in rows.values() if r["fails"]], key=lambda r: -(r.get("overall") or 0))
    flagged = sorted([r for r in rows.values() if r["signals"]], key=lambda r: (-len(r["signals"]), r.get("rank") or 9999))
    slim = lambda r, h=False: {k: v for k, v in r.items() if h or k != "hist"}   # noqa: E731
    out = {
        "updated": now.isoformat(timespec="minutes"),
        "universe": n, "ranked": len(ranked),
        "settings": {"max_rank": C.UNIVERSE_MAX_RANK, "max_value": C.UNIVERSE_MAX_VALUE, "sig": C.SIG,
                     "screens": C.SCREENS, "upside_high": C.UPSIDE_HIGH, "stability_high": C.STABILITY_HIGH},
        "pillars": {k: {"label": v["label"], "w": v["w"], "desc": v["desc"],
                        "metrics": {mk: {"w": mw, "dir": md, "label": ml} for mk, (mw, md, ml) in v["metrics"].items()}}
                    for k, v in C.PILLARS.items()},
        "sig_labels": signals.SIG_LABEL,
        "rankings": [slim(r, True) for r in ranked],
        "screened": [slim(r, True) for r in screened],
        "signals": [slim(r) for r in flagged],
        "watch": watch,
        "history": hist,
        "rates": rates,
        "gauge": gauge,
        "status": status,
    }
    save(os.path.join(C.DOCS, "data.json"), out)
    print(f"scanned {n} metros, ranked {len(ranked)}, {len(flagged)} with signals |",
          {k: v["fresh"] for k, v in status.items()})


if __name__ == "__main__":
    main()
