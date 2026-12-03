"""Scan every metro: build monthly features, fire signals (with streaks), and rank the universe."""
from . import config as C
from .fetch import mkey


def madd(ym, n):
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + n
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


class S:
    """One monthly series; positions are counted back from its own latest month."""
    def __init__(self, pts, scale=1.0):
        self.d = {k: v * scale for k, v in (pts or [])}
        self.last = max(self.d) if self.d else None

    def at(self, k):
        return self.d.get(madd(self.last, -k)) if self.last else None

    def chg(self, k, back):            # ratio change
        a, b = self.at(k), self.at(k + back)
        return a / b - 1 if a is not None and b else None

    def diff(self, k, back):           # level change
        a, b = self.at(k), self.at(k + back)
        return a - b if a is not None and b is not None else None

    def month(self, k=0):
        return madd(self.last, -k) if self.last else None


def _ann3(s, k):
    c = s.chg(k, 3)
    return (1 + c) ** 4 - 1 if c is not None else None


def _sub(a, b):
    return a - b if a is not None and b is not None else None


def features(z, b, a, name):
    rent, val = S(z["rent"].get(name, {}).get("pts")), S(z["value"].get(name, {}).get("pts"))
    cuts_pts = z["cuts"].get(name, {}).get("pts") or []
    cuts = S(cuts_pts, 0.01 if cuts_pts and max(v for _, v in cuts_pts) > 1 else 1.0)   # % or fraction
    dtp, invt = S(z["dtp"].get(name, {}).get("pts")), S(z["invt"].get(name, {}).get("pts"))
    lab = b.get(mkey(name), {})
    ur, emp = S(lab.get("unemp"), 0.01), S(lab.get("emp"))

    def at(k):
        f = {}
        r, v = rent.at(k), val.at(k)
        f["rent"], f["value"] = r, v
        f["yield"] = r * 12 / v if r and v else None
        f["rent_yoy"], f["value_yoy"] = rent.chg(k, 12), val.chg(k, 12)
        f["spread"] = _sub(f["rent_yoy"], f["value_yoy"])
        f["rent_accel"] = _sub(_ann3(rent, k), f["rent_yoy"])
        f["jobs_yoy"] = emp.chg(k, 12)
        f["jobs_accel"] = _sub(f["jobs_yoy"], emp.chg(k + 6, 12))
        f["unemp"], f["unemp_chg"] = ur.at(k), ur.diff(k, 12)
        f["cuts"], f["cuts_chg"] = cuts.at(k), cuts.diff(k, 12)
        f["dtp_pct"], f["invt_pct"] = dtp.chg(k, 12), invt.chg(k, 12)
        return f

    months = {"rent": rent.month(), "value": val.month(), "jobs": emp.month(), "unemp": ur.month(),
              "cuts": cuts.month(), "dtp": dtp.month(), "invt": invt.month()}
    hist = {"rent": (z["rent"].get(name, {}).get("pts") or [])[-25:], "value": (z["value"].get(name, {}).get("pts") or [])[-25:]}
    return at, months, hist


def census(a, name):
    k, yrs = mkey(name), sorted(a, reverse=True)
    cur = next(((y, a[y][k]) for y in yrs if k in a[y]), (None, None))
    y0, r0 = cur
    if not r0:
        return {}, None
    out = {"pop": r0.get("pop"), "income": r0.get("income"),
           "renter_share": r0["rent_occ"] / r0["occ"] if r0.get("rent_occ") and r0.get("occ") else None}
    prev = a.get(str(int(y0) - 1), {}).get(k)
    same = prev and prev.get("code") == r0.get("code")              # only compare matching metro boundaries
    out["pop_yoy"] = r0["pop"] / prev["pop"] - 1 if same and prev.get("pop") and r0.get("pop") else None
    return out, y0


# ---- signals ---------------------------------------------------------------------------------
def _pp(x):
    return f"{abs(x) * 100:.1f}"


def rules(f, f3):
    P = C.SIG
    out = {}
    s = f["spread"]
    if s is not None and s >= P["yields_widening"]["spread_min"] and (f3["spread"] is None or s > f3["spread"]):
        out["yields_widening"] = (s, f"Rents up {_pp(f['rent_yoy'])}% in a year vs home values "
                                  f"{'up' if f['value_yoy'] >= 0 else 'down'} {_pp(f['value_yoy'])}%, and the gap is growing")
    ac = f["rent_accel"]
    if ac is not None and ac >= P["rent_turning"]["accel_min"]:
        out["rent_turning"] = (ac, f"Rent growth speeding up: {_pp(ac + f['rent_yoy'])}% annualized over 3 months "
                               f"vs {_pp(f['rent_yoy'])}% over the year")
    j, v = f["jobs_yoy"], f["value_yoy"]
    if j is not None and v is not None and j >= P["jobs_ahead"]["jobs_min"] and v <= P["jobs_ahead"]["value_max"]:
        out["jobs_ahead"] = (j - v, f"Jobs up {_pp(j)}% in a year while home values are "
                             f"{'up' if v >= 0 else 'down'} {_pp(v)}%: demand ahead of prices")
    sw = P["sellers_weakening"]
    cc, dp, ip = f["cuts_chg"], f["dtp_pct"], f["invt_pct"]
    if ip is not None and ip >= sw["invt_pct"] and ((cc is not None and cc >= sw["cuts_pp"]) or (dp is not None and dp >= sw["dtp_pct"])):
        bits = [f"inventory up {_pp(ip)}%"]
        if cc is not None and cc >= sw["cuts_pp"]:
            bits.append(f"price cuts up {_pp(cc)} pts")
        if dp is not None and dp >= sw["dtp_pct"]:
            bits.append(f"homes taking {_pp(dp)}% longer to go pending")
        out["sellers_weakening"] = ((cc or 0) + (dp or 0) / 4 + ip / 4, "Sellers losing leverage: " + ", ".join(bits) + " vs a year ago")
    uc = f["unemp_chg"]
    if uc is not None and uc <= -P["unemp_falling"]["drop_pp"]:
        out["unemp_falling"] = (-uc, f"Unemployment down {_pp(uc)} pts in a year, to {f['unemp'] * 100:.1f}%")
    return out


SIG_LABEL = {"yields_widening": "Yields widening", "rent_turning": "Rent momentum", "jobs_ahead": "Jobs ahead of prices",
             "sellers_weakening": "Sellers weakening", "unemp_falling": "Unemployment falling"}


# ---- ranking ---------------------------------------------------------------------------------
def _pct_rank(vals):
    """key -> 0..100 percentile (ties share), None stays None."""
    xs = sorted(v for v in vals.values() if v is not None)
    n = len(xs)
    out = {}
    for k, v in vals.items():
        if v is None or n < 2:
            out[k] = None
        else:
            lo = sum(1 for x in xs if x < v)
            eq = sum(1 for x in xs if x == v)
            out[k] = 100 * (lo + (eq - 1) / 2) / (n - 1)
    return out


def opp_scores(feats):
    """feats: metro -> feature dict. Returns metro -> weighted percentile score (0-100)."""
    pct = {}
    for k in C.OPP_WEIGHTS:
        raw = {m: (None if f.get(k) is None else (-f[k] if k in C.LOWER_IS_BETTER else f[k])) for m, f in feats.items()}
        pct[k] = _pct_rank(raw)
    out = {}
    for m in feats:
        tot = w = 0.0
        for k, wt in C.OPP_WEIGHTS.items():
            p = pct[k][m]
            if p is not None:
                tot += wt * p
                w += wt
        out[m] = round(tot / w, 1) if w >= 50 else None      # need at least half the weight to rank
    return out


def scan(z, b, a):
    names = [n for n, r in z["value"].items()
             if r["rank"] <= C.UNIVERSE_MAX_RANK and r["pts"] and r["pts"][-1][1] <= C.UNIVERSE_MAX_VALUE and n in z["rent"]]
    for w in C.WATCHLIST:
        if w["zillow"] in z["value"] and w["zillow"] not in names:
            names.append(w["zillow"])
    rows, f0, f3 = {}, {}, {}
    for n in names:
        at, months, hist = features(z, b, a, n)
        cen, cy = census(a, n)
        F = [at(k) for k in range(0, 16)]
        for f in F:
            f["pop_yoy"] = cen.get("pop_yoy")
        f0[n], f3[n] = F[0], F[3]
        sig = rules(F[0], F[3])
        sigs = []
        for sid, (strength, text) in sig.items():
            streak = 1
            while streak < 12 and sid in rules(F[streak], F[streak + 3]):
                streak += 1
            sigs.append({"id": sid, "label": SIG_LABEL[sid], "text": text, "streak": streak, "strength": round(strength, 4)})
        rows[n] = {"name": n, "state": z["value"][n]["state"], "size_rank": z["value"][n]["rank"],
                   "f": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in F[0].items()},
                   "census": cen, "census_year": cy, "months": months, "signals": sigs, "hist": hist,
                   "watch": any(w["zillow"] == n for w in C.WATCHLIST)}
    s0, s3 = opp_scores(f0), opp_scores(f3)
    order0 = sorted([n for n in rows if s0[n] is not None], key=lambda n: -s0[n])
    order3 = sorted([n for n in rows if s3[n] is not None], key=lambda n: -s3[n])
    r3 = {n: i + 1 for i, n in enumerate(order3)}
    for i, n in enumerate(order0):
        rows[n]["opp"], rows[n]["rank"] = s0[n], i + 1
        rows[n]["rank_chg"] = (r3[n] - (i + 1)) if n in r3 else None    # + = climbed
    # signal rarity: how many metros fire each signal right now
    counts = {}
    for r in rows.values():
        for s in r["signals"]:
            counts[s["id"]] = counts.get(s["id"], 0) + 1
    for r in rows.values():
        for s in r["signals"]:
            s["share"] = round(counts[s["id"]] / max(1, len(rows)), 3)
    return rows, len(names)
