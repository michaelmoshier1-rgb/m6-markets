"""Daily run: pull data, scan every metro for signals, rank them, score the watchlist, write docs/data.json."""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from . import fetch, score, signals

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


def main():
    now = datetime.now(ET)
    today = now.strftime("%Y-%m-%d")
    z, s1 = fetch.zillow()
    b, s2 = fetch.bls()
    a, s3 = fetch.acs()
    rate, s4 = fetch.fred(C.RATE_SERIES)
    status = {k: {"fresh": f, "error": e} for st in (s1, s2, s3, s4) for k, (f, e) in st.items()}

    rows, n = signals.scan(z, b, a)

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
        if not r:
            watch.append({"key": w["key"], "name": w["name"], "score": None, "parts": [], "missing": ["no data"], "vals": {}, "asof": {}})
            continue
        vals, asof = score.watch_vals(r, w)
        sc, parts, missing = score.score(vals)
        watch.append({"key": w["key"], "name": w["name"], "zillow": w["zillow"], "st": r["state"], "score": sc,
                      "parts": parts, "missing": missing, "vals": vals, "asof": asof,
                      "opp_rank": r.get("rank"), "rank_chg": r.get("rank_chg"), "signals": r["signals"]})

    hist = [h for h in load(HIST, []) if h["d"] != today]
    hist.append({"d": today, "s": {w["key"]: w["score"] for w in watch},
                 "r": {w["key"]: w.get("opp_rank") for w in watch}})
    hist = hist[-C.HISTORY_DAYS:]
    save(HIST, hist)

    ranked = sorted([r for r in rows.values() if r.get("rank")], key=lambda r: r["rank"])
    flagged = [r for r in rows.values() if r["signals"]]
    flagged.sort(key=lambda r: (-len(r["signals"]), r.get("rank") or 9999))
    slim = lambda r, h=False: {k: v for k, v in r.items() if h or k != "hist"}   # noqa: E731
    out = {
        "updated": now.isoformat(timespec="minutes"),
        "universe": n, "ranked": len(ranked),
        "settings": {"max_rank": C.UNIVERSE_MAX_RANK, "max_value": C.UNIVERSE_MAX_VALUE, "gold": C.GOLD_SCORE,
                     "opp_weights": C.OPP_WEIGHTS, "sig": C.SIG},
        "sig_labels": signals.SIG_LABEL,
        "signals": [slim(r, True) for r in flagged],
        "rankings": [slim(r) for r in ranked],
        "watch": watch,
        "rubric": [{"key": k, "label": l, "w": w, "bad": bd, "good": gd, "fmt": f} for k, l, w, bd, gd, f in C.RUBRIC],
        "history": hist,
        "rate": {"series": C.RATE_SERIES, "points": rate[-260:]},
        "status": status,
    }
    save(os.path.join(C.DOCS, "data.json"), out)
    print(f"scanned {n} metros, ranked {len(ranked)}, {len(flagged)} with signals |",
          {k: v["fresh"] for k, v in status.items()})


if __name__ == "__main__":
    main()
