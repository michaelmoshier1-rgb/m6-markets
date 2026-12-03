"""Scan every metro, measure the four pillars (growth, momentum, stability, deal fit), apply the screens,
and rank. Pillar scores are percentiles across all scanned metros, so 100 = best of the group."""
import statistics

from . import config as C
from .fetch import mkey
from .signals import SIG_LABEL, features, rules


def _ratio(a, b):
    return a / b if a is not None and b else None


def _ann(a, b, yrs):
    return (a / b) ** (1 / yrs) - 1 if a and b and yrs > 0 else None


# ---- metrics that don't change month to month -----------------------------------------------
def census_metrics(years, ind, latest, name):
    k, out = mkey(name), {}
    cur = years.get(str(latest), {}).get(k) if latest else None
    if not cur:
        return out, None
    out["pop"], out["income"] = cur.get("pop"), cur.get("income")
    out["renter_share"] = _ratio(cur.get("rent_occ"), cur.get("occ"))
    out["poverty"] = _ratio(cur.get("pov"), cur.get("pov_univ"))
    fr, rv, ro = cur.get("for_rent"), cur.get("rented_vacant"), cur.get("rent_occ")
    out["rent_vacancy"] = fr / (fr + (rv or 0) + ro) if fr is not None and ro else None
    mf = [cur.get(x) for x in ("u2", "u3_4", "u5_9", "u10_19")]
    out["small_mf"] = sum(mf) / cur["units"] if all(v is not None for v in mf) and cur.get("units") else None
    old = [cur.get(x) for x in ("b70s", "b60s", "b50s", "b40s", "b39")]
    out["pre1980"] = sum(old) / cur["built_tot"] if all(v is not None for v in old) and cur.get("built_tot") else None
    out["tax_rate"] = _ratio(cur.get("med_tax"), cur.get("med_value"))
    if out["pre1980"] is not None and not 0 <= out["pre1980"] <= 1:
        out["pre1980"] = None
    if k in ind:
        tot = sum(ind[k])
        out["diversity"] = 1 - sum((v / tot) ** 2 for v in ind[k]) if tot else None
    # 5-year growth: the oldest comparable year 4-6 years back, same metro boundaries only
    prev1 = years.get(str(latest - 1), {}).get(k)
    out["pop_yoy"] = _ann(cur.get("pop"), prev1.get("pop"), 1) if prev1 and prev1.get("code") == cur.get("code") else None
    for back in (5, 4, 6):
        old = years.get(str(latest - back), {}).get(k)
        if old and old.get("code") == cur.get("code"):
            out["pop_5y"] = _ann(cur.get("pop"), old.get("pop"), back)
            out["income_5y"] = _ann(cur.get("income"), old.get("income"), back)
            break
    return out, latest


def _avg12(emp, end_ym):
    from .signals import madd
    vals = [emp.d.get(madd(end_ym, -i)) for i in range(12)]
    return sum(vals) / 12 if all(v is not None for v in vals) else None


def history_metrics(series):
    """Downturn and volatility measures from long Zillow/BLS histories."""
    out = {}
    v, e = series["value"].d, series["emp"].d
    pk = [x for m, x in v.items() if "2005-01" <= m <= "2009-12"]
    if pk:
        peak_m = max((m for m in v if "2005-01" <= m <= "2009-12"), key=lambda m: v[m])
        tr = [x for m, x in v.items() if peak_m <= m <= "2014-12"]
        out["price_dd"] = 1 - min(tr) / v[peak_m] if tr else None
    # jobs: 12-month averages remove seasonality (BLS metro employment isn't seasonally adjusted)
    ann = {}
    for y in range(2001, 2027):
        a = _avg12(series["emp"], f"{y}-12")
        if a:
            ann[y] = a
    pre = [ann[y] for y in (2006, 2007, 2008) if y in ann]
    post = [ann[y] for y in (2009, 2010, 2011) if y in ann]
    if pre and post:
        out["jobs_dd"] = max(0.0, 1 - min(post) / max(pre))
    feb, apr = e.get("2020-02"), e.get("2020-04")
    out["covid_dd"] = max(0.0, 1 - apr / feb) if feb and apr else None
    yo = [ann[y] / ann[y - 1] - 1 for y in ann if y - 1 in ann and y >= 2012 and y not in (2020, 2021)]
    out["jobs_vol"] = statistics.pstdev(yo) if len(yo) >= 5 else None
    dec = {int(m[:4]): x for m, x in v.items() if m.endswith("-12")}
    py = [dec[y] / dec[y - 1] - 1 for y in dec if y - 1 in dec and y >= 2012]
    out["price_vol"] = statistics.pstdev(py) if len(py) >= 5 else None
    return out


def liquidity(z, name, pop):
    pts = (z.get("sales", {}).get(name, {}) or {}).get("pts") or []
    last = [x for _, x in pts[-12:]]
    return sum(last) / pop * 1000 if len(last) == 12 and pop else None


# ---- percentiles and pillar scores ----------------------------------------------------------
def _pct(vals):
    xs = sorted(v for v in vals.values() if v is not None)
    n, out = len(xs), {}
    for k, v in vals.items():
        if v is None or n < 2:
            out[k] = None
        else:
            lo = sum(1 for x in xs if x < v)
            eq = sum(1 for x in xs if x == v)
            out[k] = 100 * (lo + (eq - 1) / 2) / (n - 1)
    return out


def pillar_scores(M, pillar):
    """M: metro -> metrics. Returns (metro -> score or None, metro -> {metric: percentile})."""
    spec = C.PILLARS[pillar]["metrics"]
    pct = {}
    for key, (w, d, _) in spec.items():
        pct[key] = _pct({m: (None if M[m].get(key) is None else d * M[m][key]) for m in M})
    tot_w = sum(w for w, _, _ in spec.values())
    score, parts = {}, {}
    for m in M:
        s = ws = 0.0
        parts[m] = {}
        for key, (w, _, _) in spec.items():
            p = pct[key][m]
            parts[m][key] = None if p is None else round(p)
            if p is not None:
                s += w * p
                ws += w
        score[m] = round(s / ws, 1) if ws >= tot_w * C.MIN_PILLAR_WEIGHT / 100 else None
    return score, parts


def combine(P):
    """P: pillar -> metro -> score. Overall = weighted average of the pillars a metro has."""
    out = {}
    for m in P["growth"]:
        s = ws = 0.0
        for pl, spec in C.PILLARS.items():
            v = P[pl][m]
            if v is not None:
                s += spec["w"] * v
                ws += spec["w"]
        out[m] = round(s / ws, 1) if ws >= 60 else None
    return out


def upside(P, m):
    g, mo = P["growth"][m], P["momentum"][m]
    if g is None or mo is None:
        return g if mo is None else mo
    wg, wm = C.PILLARS["growth"]["w"], C.PILLARS["momentum"]["w"]
    return round((wg * g + wm * mo) / (wg + wm), 1)


def quadrant(up, stab):
    if up is None or stab is None:
        return None
    hi_u, hi_s = up >= C.UPSIDE_HIGH, stab >= C.STABILITY_HIGH
    return "Buy zone" if hi_u and hi_s else "Speculative" if hi_u else "Core" if hi_s else "Lagging"


# ---- the scan -------------------------------------------------------------------------------
TIME_KEYS = ("rent", "value", "yield", "rent_yoy", "value_yoy", "spread", "rent_accel", "jobs_yoy", "jobs_accel",
             "unemp", "unemp_chg", "cuts", "cuts_chg", "dtp_pct", "invt_pct", "rent_5y", "value_5y", "jobs_5y")


def scan(z, b, years, ind, latest):
    names = [n for n, r in z["value"].items()
             if r["rank"] <= C.UNIVERSE_MAX_RANK and r["pts"] and r["pts"][-1][1] <= C.UNIVERSE_MAX_VALUE and n in z["rent"]]
    for w in C.WATCHLIST:
        if w["zillow"] in z["value"] and w["zillow"] not in names:
            names.append(w["zillow"])

    rows, M0, M3 = {}, {}, {}
    for n in names:
        at, months, hist, series = features(z, b, None, n)
        cen, cy = census_metrics(years, ind, latest, n)
        const = dict(cen)
        const.update(history_metrics(series))
        const["liquidity"] = liquidity(z, n, cen.get("pop"))
        F = [at(k) for k in range(0, 16)]
        sig = rules(F[0], F[3])
        sigs = []
        for sid, (strength, text) in sig.items():
            streak = 1
            while streak < 12 and sid in rules(F[streak], F[streak + 3]):
                streak += 1
            sigs.append({"id": sid, "label": SIG_LABEL[sid], "text": text, "streak": streak, "strength": round(strength, 4)})

        def metrics(f, nsig):
            mm = dict(const)
            mm.update({k: f.get(k) for k in TIME_KEYS})
            fund = [x for x in (mm.get("jobs_5y"), mm.get("pop_5y"), mm.get("income_5y")) if x is not None]
            mm["underpriced"] = (sum(fund) / len(fund) - mm["value_5y"]) if fund and mm.get("value_5y") is not None else None
            mm["n_signals"] = nsig
            return mm

        M0[n] = metrics(F[0], len(sigs))
        M3[n] = metrics(F[3], len(rules(F[3], F[6])))
        rows[n] = {"name": n, "state": z["value"][n]["state"], "size_rank": z["value"][n]["rank"],
                   "m": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in M0[n].items()},
                   "census_year": cy, "months": months, "signals": sigs, "hist": hist,
                   "watch": any(w["zillow"] == n for w in C.WATCHLIST)}

    def rank_all(M):
        P, parts = {}, {}
        for pl in C.PILLARS:
            P[pl], parts[pl] = pillar_scores(M, pl)
        return P, parts, combine(P)

    P0, parts0, over0 = rank_all(M0)
    P3, _, over3 = rank_all(M3)

    # screens
    stab_pct = _pct({n: P0["stability"][n] for n in rows})
    for n, r in rows.items():
        fails = []
        sp = stab_pct[n]
        if sp is not None and sp < C.SCREENS["stability_pct"]:
            fails.append("Stability in the bottom %d%%" % C.SCREENS["stability_pct"])
        y = r["m"].get("yield")
        if y is not None and y < C.SCREENS["min_yield"]:
            fails.append(f"Rent yield {y * 100:.1f}% (min {C.SCREENS['min_yield'] * 100:.1f}%)")
        mf = r["m"].get("small_mf")
        if mf is not None and mf < C.SCREENS["min_small_mf"]:
            fails.append(f"Small multifamily {mf * 100:.0f}% of homes (min {C.SCREENS['min_small_mf'] * 100:.0f}%)")
        r["fails"] = fails
        r["pillars"] = {pl: P0[pl][n] for pl in C.PILLARS}
        r["parts"] = {pl: parts0[pl][n] for pl in C.PILLARS}
        r["overall"] = over0[n]
        r["upside"] = upside(P0, n)
        r["quadrant"] = quadrant(r["upside"], P0["stability"][n])

    def order(over):
        ok = [n for n in rows if over[n] is not None and not rows[n]["fails"]]
        return {n: i + 1 for i, n in enumerate(sorted(ok, key=lambda n: -over[n]))}

    r0, r3 = order(over0), order(over3)
    for n, r in rows.items():
        r["rank"] = r0.get(n)
        r["rank_chg"] = (r3[n] - r0[n]) if n in r0 and n in r3 else None

    counts = {}
    for r in rows.values():
        for s in r["signals"]:
            counts[s["id"]] = counts.get(s["id"], 0) + 1
    for r in rows.values():
        for s in r["signals"]:
            s["share"] = round(counts[s["id"]] / max(1, len(rows)), 3)
    return rows, len(names)
