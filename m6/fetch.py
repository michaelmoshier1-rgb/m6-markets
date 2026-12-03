"""Pull public data for every metro. Each source is cached in data/raw/ so a source that's down keeps its
last good copy (the page shows which ones were fresh)."""
import csv
import http.cookiejar
import io
import json
import os
import re
import time
import zipfile
import urllib.error
import urllib.request
from datetime import date

from . import config as C

RAW = os.path.join(C.DATA, "raw")


def _open(url, body=None):
    """Fresh cookie jar per request: some hosts (Zoho) set a cookie and redirect back to the same URL."""
    hdr = {"User-Agent": C.UA, "Accept": "*/*"}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    return opener.open(urllib.request.Request(url, data=body, headers=hdr), timeout=180)


def _get(url, tries=3):
    for i in range(tries):
        try:
            with _open(url) as r:
                txt = r.read().decode("utf-8", "replace")
            if txt.lstrip()[:1] == "<" and "api.census.gov" in url:      # Census answers errors as HTML pages
                raise RuntimeError("Census: " + re.sub(r"<[^>]+>|\s+", " ", txt)[:160].strip())
            return txt
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                body = ""
            err = RuntimeError(f"HTTP {e.code}: " + re.sub(r"<[^>]+>|\s+", " ", body)[:160].strip())
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:  # noqa: BLE001
            err = e
        time.sleep(3 * (i + 1))
    raise err


def cached(name, pull):
    """Run pull() -> str and cache it; on failure use the cache. Returns (text, fresh, error)."""
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, name)
    try:
        txt = pull()
        with open(path, "w") as f:
            f.write(txt)
        return txt, True, None
    except Exception as e:  # noqa: BLE001
        msg = str(e)[:200]
        if os.path.exists(path):
            return open(path).read(), False, msg
        return None, False, msg


def mkey(name):
    """'Indianapolis-Carmel-Greenwood, IN Metro Area' and 'Indianapolis, IN' -> 'indianapolis|IN'."""
    if not name or "," not in name:
        return None
    city, rest = name.split(",", 1)
    st = re.findall(r"[A-Z]{2}", rest)
    return f"{city.split('-')[0].strip().lower()}|{st[0]}" if st else None


# ---- Zillow ----------------------------------------------------------------------------------
def _zillow_parse(txt, keep_months=40):   # keep_months=None keeps all
    """RegionName -> {"rank", "state", "pts": [(YYYY-MM, value)]} for metros (not the US row)."""
    out = {}
    if not txt:
        return out
    rd = csv.reader(io.StringIO(txt))
    head = next(rd)
    col = {h: i for i, h in enumerate(head)}
    dcols = [(i, h[:7]) for i, h in enumerate(head) if len(h) >= 7 and h[:4].isdigit() and h[4] == "-"]
    if keep_months:
        dcols = dcols[-keep_months:]
    for row in rd:
        if len(row) < len(head) or row[col.get("RegionType", 3)].lower() == "country":
            continue
        pts = [(d, float(row[i])) for i, d in dcols if row[i] not in ("", "NA")]
        try:
            rank = int(float(row[col["SizeRank"]]))
        except (ValueError, KeyError):
            rank = 9999
        out[row[col["RegionName"]]] = {"rank": rank, "state": row[col.get("StateName", 4)], "pts": pts}
    return out


def zillow():
    data, status = {}, {}
    for name, url in C.ZILLOW.items():
        txt, fresh, err = cached(f"z_{name}.csv", lambda u=url: _get(u))
        data[name] = _zillow_parse(txt, None if name in C.ZILLOW_FULL else 40)
        status["zillow_" + name] = (fresh, err)
    return data, status


# ---- BLS LAUS bulk files (every metro) -------------------------------------------------------
def _bls_pull():
    y0 = C.BLS_FROM_YEAR
    areas = {}
    rd = csv.reader(io.StringIO(_get(C.BLS_AREA)), delimiter="\t")
    head = [h.strip() for h in next(rd)]
    ci, ti = head.index("area_code"), head.index("area_text")
    for r in rd:
        if len(r) > ti and r[ci].strip().startswith("MT"):
            areas[r[ci].strip()] = r[ti].strip()
    series = {}
    with _open(C.BLS_DATA) as resp:
        first = True
        for raw in resp:
            line = raw.decode("utf-8", "replace")
            if first:
                first = False
                continue
            p = line.split("\t")
            if len(p) < 4:
                continue
            sid, yr, per, val = p[0].strip(), p[1].strip(), p[2].strip(), p[3].strip()
            if len(sid) < 20 or sid[2] != "U" or sid[-2:] not in ("03", "05") or not yr.isdigit() or int(yr) < y0:
                continue
            if not per.startswith("M") or per == "M13":
                continue
            try:
                v = float(val)
            except ValueError:
                continue                                   # "-" = not published
            series.setdefault(sid, []).append((f"{yr}-{per[1:]}", v))
    out = {}
    for sid, pts in series.items():
        area = sid[3:18]
        k = mkey(areas.get(area))
        if not k:
            continue
        rec = out.setdefault(k, {"name": areas[area]})
        rec["unemp" if sid.endswith("03") else "emp"] = sorted(pts)
    if len(out) < 50:
        raise RuntimeError(f"BLS: only {len(out)} metros parsed")
    return json.dumps(out)


def bls():
    txt, fresh, err = cached("bls_metros.json", _bls_pull)
    return (json.loads(txt) if txt else {}), {"bls": (fresh, err)}


# ---- Census ACS 1-year (all metros) ----------------------------------------------------------
ACS_VARS = {
    "B01003_001E": "pop", "B19013_001E": "income", "B25003_001E": "occ", "B25003_003E": "rent_occ",
    "B17001_001E": "pov_univ", "B17001_002E": "pov",
    "B25004_002E": "for_rent", "B25004_003E": "rented_vacant",
    "B25024_001E": "units", "B25024_004E": "u2", "B25024_005E": "u3_4", "B25024_006E": "u5_9", "B25024_007E": "u10_19",
    "B25034_001E": "built_tot", "B25034_007E": "b70s", "B25034_008E": "b60s", "B25034_009E": "b50s",
    "B25034_010E": "b40s", "B25034_011E": "b39",
    "B25103_001E": "med_tax", "B25077_001E": "med_value",
}
ACS_BASE = {"B01003_001E": "pop", "B19013_001E": "income"}          # all that older years need
IND_VARS = [f"DP03_00{n}E" for n in range(33, 46)]                   # 13 industry groups (employed 16+)
GEO = "metropolitan statistical area/micropolitan statistical area"
# requested in small groups so one bad variable can't sink the rest
GROUPS = [
    ["B01003_001E", "B19013_001E"],
    ["B25003_001E", "B25003_003E", "B25004_002E", "B25004_003E", "B17001_001E", "B17001_002E"],
    ["B25024_001E", "B25024_004E", "B25024_005E", "B25024_006E", "B25024_007E"],
    ["B25034_001E", "B25034_007E", "B25034_008E", "B25034_009E", "B25034_010E", "B25034_011E"],
    ["B25103_001E", "B25077_001E"],
]


def _acs_url(base, y, vars_):
    key = f"&key={C.CENSUS_KEY}" if C.CENSUS_KEY else ""
    return base.format(y=y) + "?get=NAME," + ",".join(vars_) + "&for=" + urllib.request.quote(GEO) + ":*" + key


def _merge(tables):
    """Join several Census responses on the metro code into one header + rows table."""
    head, rows = ["NAME"], {}
    for t in tables:
        h = t[0]
        gi, ni = h.index(GEO), h.index("NAME")
        cols = [i for i, x in enumerate(h) if x not in ("NAME", GEO)]
        head += [h[i] for i in cols]
        for r in t[1:]:
            rec = rows.setdefault(r[gi], {"NAME": r[ni], GEO: r[gi]})
            for i in cols:
                rec[h[i]] = r[i]
    head.append(GEO)
    return [head] + [[rec.get(c) for c in head] for rec in rows.values()]


def _acs_pull():
    """Latest ACS year (full detail + industries), the year before, and ~5 years back (pop, income)."""
    if not C.CENSUS_KEY:
        raise RuntimeError("Census: no CENSUS_KEY secret set")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", C.CENSUS_KEY):     # describe the problem without printing the key
        raise RuntimeError(f"Census: the CENSUS_KEY secret doesn't look like a Census key (expected 40 letters/numbers, "
                           f"got {len(C.CENSUS_KEY)} characters{', with spaces' if ' ' in C.CENSUS_KEY else ''})")
    errs = []
    got, latest = {}, None
    for y in range(date.today().year - 1, date.today().year - 5, -1):
        try:
            got[str(y)] = json.loads(_get(_acs_url(C.ACS_URL, y, GROUPS[0]), tries=2))
            latest = y
            break
        except Exception as e:  # noqa: BLE001 - that year isn't published yet
            errs.append(f"{y}: {e}")
    if latest is None:
        if any("Invalid Key" in e for e in errs):
            raise RuntimeError("Census says the key is invalid: it's the right format, so it probably hasn't been "
                               "activated yet (click the link in Census's email) or a different key was saved")
        raise RuntimeError("ACS: no year available | " + " | ".join(errs)[:300])
    parts = [got[str(latest)]]
    for g in GROUPS[1:]:
        try:
            parts.append(json.loads(_get(_acs_url(C.ACS_URL, latest, g), tries=2)))
        except Exception as e:  # noqa: BLE001
            errs.append(f"{latest} {g[0][:6]}: {e}")
    got[str(latest)] = _merge(parts)
    for y in [latest - 1, latest - 5, latest - 4, latest - 6]:
        if str(y) in got or (y < latest - 1 and any(int(k) <= latest - 4 for k in got)):
            continue
        try:
            got[str(y)] = json.loads(_get(_acs_url(C.ACS_URL, y, list(ACS_BASE)), tries=2))
        except Exception:  # noqa: BLE001 (2020 has no standard 1-year release)
            continue
    prof = None
    try:
        prof = json.loads(_get(_acs_url(C.ACS_PROFILE_URL, latest, IND_VARS), tries=2))
    except Exception as e:  # noqa: BLE001
        errs.append(f"industries: {e}")
    return json.dumps({"years": got, "latest": latest, "industry": prof, "warnings": errs[-6:]})


def _num(x):
    try:
        v = float(x)
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


def acs():
    """({year: {metro key: vals}}, {metro key: [13 industry counts]}, latest year)."""
    txt, fresh, err = cached("acs.json", _acs_pull)
    years, ind, latest = {}, {}, None
    if txt:
        js = json.loads(txt)
        latest = js.get("latest")
        for y, rows in js.get("years", {}).items():
            head, tab = rows[0], {}
            for r in rows[1:]:
                rec = dict(zip(head, r))
                k = mkey(rec.get("NAME"))
                if k:
                    vals = {name: _num(rec.get(v)) for v, name in ACS_VARS.items() if v in rec}
                    vals["code"] = rec.get(GEO)
                    tab[k] = vals
            years[y] = tab
        if js.get("industry"):
            rows = js["industry"]
            head = rows[0]
            for r in rows[1:]:
                rec = dict(zip(head, r))
                k = mkey(rec.get("NAME"))
                vals = [_num(rec.get(v)) for v in IND_VARS]
                if k and all(v is not None for v in vals):
                    ind[k] = vals
    if txt and fresh and json.loads(txt).get("warnings"):
        err = "partial: " + " | ".join(json.loads(txt)["warnings"])[:300]
    return years, ind, latest, {"census": (fresh, err)}


# ---- Census gazetteer (map coordinates; changes about once a year) -------------------------
def _coords_pull():
    with _open(C.GAZETTEER) as r:
        raw = r.read()
    zf = zipfile.ZipFile(io.BytesIO(raw))
    txt = zf.read(zf.namelist()[0]).decode("latin-1")
    rd = csv.reader(io.StringIO(txt), delimiter="\t")
    head = [h.strip().upper() for h in next(rd)]
    ni, la, lo = head.index("NAME"), head.index("INTPTLAT"), head.index("INTPTLONG")
    out = {}
    for r in rd:
        k = mkey(r[ni].strip()) if len(r) > lo else None
        if k:
            try:
                out[k] = [round(float(r[la]), 4), round(float(r[lo]), 4)]
            except ValueError:
                pass
    if len(out) < 300:
        raise RuntimeError(f"Gazetteer: only {len(out)} metros")
    return json.dumps(out)


def coords():
    path = os.path.join(RAW, "coords.json")
    if os.path.exists(path):                       # cached copy is fine: metro centers don't move
        try:
            return json.load(open(path)), {"map_coords": (True, None)}
        except ValueError:
            pass
    txt, fresh, err = cached("coords.json", _coords_pull)
    return (json.loads(txt) if txt else {}), {"map_coords": (fresh, err)}


# ---- FRED ------------------------------------------------------------------------------------
def fred(sid):
    txt, fresh, err = cached(f"fred_{sid}.csv", lambda: _get(C.FRED_CSV.format(sid=sid)))
    pts = []
    if txt:
        rd = csv.reader(io.StringIO(txt))
        next(rd, None)
        for row in rd:
            if len(row) >= 2 and row[1] not in ("", "."):
                try:
                    pts.append((row[0], float(row[1])))
                except ValueError:
                    pass
    return pts, {"fred_rate": (fresh, err)}
