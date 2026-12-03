"""Turn the raw pulls into one metric set per market and score it with the rubric in config.py."""
from . import config as C


def watch_vals(row, w):
    """Watchlist scorecard inputs from a scanned metro row."""
    f, c = row["f"], row["census"]
    vals = {"rent": f["rent"], "value": f["value"], "rent_yield": f["yield"], "rent_yoy": f["rent_yoy"],
            "value_yoy": f["value_yoy"], "jobs_yoy": f["jobs_yoy"], "unemp": f["unemp"], "unemp_chg": f["unemp_chg"],
            "pop": c.get("pop"), "pop_yoy": c.get("pop_yoy"), "income": c.get("income"),
            "renter_share": c.get("renter_share"), "landlord": w.get("landlord")}
    m, cy = row["months"], row["census_year"]
    asof = {"rent": m["rent"], "value": m["value"], "rent_yield": max(m["rent"] or "", m["value"] or "") or None,
            "rent_yoy": m["rent"], "value_yoy": m["value"], "jobs_yoy": m["jobs"], "unemp": m["unemp"],
            "pop": cy, "pop_yoy": cy if c.get("pop_yoy") is not None else None, "income": cy, "renter_share": cy,
            "landlord": "fixed"}
    return vals, asof


def sub_score(v, bad, good):
    if v is None:
        return None
    t = (v - bad) / (good - bad)
    return round(100 * max(0.0, min(1.0, t)), 1)


def score(vals):
    parts, wsum, tot, missing = [], 0, 0.0, []
    for key, label, w, bad, good, fmt in C.RUBRIC:
        s = sub_score(vals.get(key), bad, good)
        parts.append({"key": key, "label": label, "w": w, "bad": bad, "good": good, "fmt": fmt,
                      "v": vals.get(key), "s": s})
        if s is None:
            missing.append(label)
        else:
            wsum += w
            tot += w * s
    return (round(tot / wsum, 1) if wsum else None), parts, missing
