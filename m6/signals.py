"""Monthly features for one metro (any month back) and the signal rules."""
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

    def chg_near(self, k, back, tries=3):
        """Like chg, but if a month is missing (e.g. BLS skipped Oct 2025 in the shutdown) use the nearest earlier month."""
        for j in range(tries):
            c = self.chg(k + j, back)
            if c is not None:
                return c
        return None

    def at_near(self, k, tries=3):
        for j in range(tries):
            v = self.at(k + j)
            if v is not None:
                return v
        return None

    def diff_near(self, k, back, tries=3):
        for j in range(tries):
            c = self.diff(k + j, back)
            if c is not None:
                return c
        return None

    def month(self, k=0):
        return madd(self.last, -k) if self.last else None


def _ann3(s, k):
    c = s.chg(k, 3)
    return (1 + c) ** 4 - 1 if c is not None else None


def _ann(c, yrs):
    return (1 + c) ** (1 / yrs) - 1 if c is not None and c > -1 else None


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
        f["jobs_yoy"] = emp.chg_near(k, 12)
        f["jobs_accel"] = _sub(f["jobs_yoy"], emp.chg_near(k + 6, 12))
        f["unemp"], f["unemp_chg"] = ur.at_near(k), ur.diff_near(k, 12)
        f["cuts"], f["cuts_chg"] = cuts.at(k), cuts.diff(k, 12)
        f["dtp_pct"], f["invt_pct"] = dtp.chg(k, 12), invt.chg(k, 12)
        f["rent_5y"], f["value_5y"], f["jobs_5y"] = _ann(rent.chg(k, 60), 5), _ann(val.chg(k, 60), 5), _ann(emp.chg_near(k, 60), 5)
        return f

    months = {"rent": rent.month(), "value": val.month(), "jobs": emp.month(), "unemp": ur.month(),
              "cuts": cuts.month(), "dtp": dtp.month(), "invt": invt.month()}
    hist = {"rent": (z["rent"].get(name, {}).get("pts") or [])[-61:], "value": (z["value"].get(name, {}).get("pts") or [])[-61:]}
    series = {"value": val, "emp": emp}
    return at, months, hist, series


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
        out["unemp_falling"] = (-uc, f"Unemployment down {_pp(uc)} pts in a year" + (f", to {f['unemp'] * 100:.1f}%" if f['unemp'] is not None else ""))
    return out


SIG_LABEL = {"yields_widening": "Yields widening", "rent_turning": "Rent momentum", "jobs_ahead": "Jobs ahead of prices",
             "sellers_weakening": "Sellers weakening", "unemp_falling": "Unemployment falling"}
