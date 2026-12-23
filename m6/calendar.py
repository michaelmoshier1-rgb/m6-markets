"""Pull the published Zoho compliance-calendar sheet -> docs/calendar.json + docs/M6_Compliance_Calendar.ics (hourly)."""
import csv
import io
import json
import re
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C
from .fetch import _get
from .tasks import _date

ET = ZoneInfo("America/New_York")
CATS = ["Federal tax", "State filing", "Registered agent", "Member tax", "Property tax", "Internal"]


def _cat(t):
    t = (t or "").strip().lower()
    for c in CATS:
        if c.lower() == t:
            return c
    for key, c in (("federal", "Federal tax"), ("irs", "Federal tax"), ("state", "State filing"), ("agent", "Registered agent"),
                   ("member", "Member tax"), ("personal", "Member tax"), ("property", "Property tax")):
        if key in t:
            return c
    return "Internal"


def _label(title):
    """Fallback bubble text when the sheet's Label is blank: first 3 words, no parentheses."""
    t = re.sub(r"\s*\([^)]*\)", "", title).replace("—", " ").split()
    return " ".join(t[:3])


SKIP = re.compile(r"^(q[1-4]|ext\.?|form|m6|est\.?|due|fee|tax|the|and|of|for|\+|&)$", re.I)


def _word(label):
    """Fallback one-word phone label: first meaningful word of the Label."""
    toks = label.split()
    keep = [t for t in toks if not SKIP.match(t)]
    if not keep and re.search(r"\best\b", label, re.I):
        return "Estimates"
    return (keep or toks or [""])[0]


def _applies(t):
    t = (t or "").strip().lower()
    if "purchase" in t:
        return "After purchase"
    if "regist" in t:
        return "When registered"
    return "Active"


def parse(txt, today):
    rows = list(csv.reader(io.StringIO(txt)))
    hi = next((i for i, r in enumerate(rows) if any(c.strip().lower() == "event" for c in r)), None)
    if hi is None:
        raise RuntimeError("no 'Event' header row found")
    head = [c.strip().lower() for c in rows[hi]]
    col = lambda *n: next((head.index(x) for x in n if x in head), None)   # noqa: E731
    ci = {k: col(*v) for k, v in {"date": ("date", "due", "due date"), "title": ("event",), "label": ("label", "short title", "short"), "word": ("word", "phone", "one word"), "cat": ("category",), "juris": ("jurisdiction",),
          "fee": ("fee", "amount"), "owner": ("owner",), "applies": ("applies",), "status": ("status",), "note": ("notes", "note"), "url": ("link", "url")}.items()}
    get = lambda r, k: r[ci[k]].strip() if ci[k] is not None and ci[k] < len(r) else ""   # noqa: E731
    out = []
    for r in rows[hi + 1:]:
        title, d = get(r, "title"), _date(get(r, "date"), today)
        st = get(r, "status").lower()
        if not title or not d or st in ("not applicable", "n/a", "na", "skip", "skipped"):
            continue
        url = get(r, "url")
        lab = get(r, "label") or _label(title)
        out.append({"date": d.isoformat(), "label": lab, "word": get(r, "word") or _word(lab), "title": title, "cat": _cat(get(r, "cat")), "juris": get(r, "juris"), "fee": get(r, "fee"),
                    "owner": get(r, "owner"), "applies": _applies(get(r, "applies")), "note": get(r, "note"),
                    "url": url if url.startswith("http") else "", "done": st in ("done", "yes", "y", "x", "complete", "completed", "filed", "paid")})
    out.sort(key=lambda e: (e["date"], e["title"]))
    return out


def _esc(t):
    return t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def ics(events):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//M6 Group LLC//Compliance Calendar//EN", "CALSCALE:GREGORIAN",
         "X-WR-CALNAME:M6 Compliance", "X-PUBLISHED-TTL:PT12H", "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "METHOD:PUBLISH"]
    for e in events:
        d0 = date.fromisoformat(e["date"])
        pre = "" if e["applies"] == "Active" else f"[{e['applies']}] "
        desc = e["note"] + f"\nOwner: {e['owner']}" + (f"\nFee: {e['fee']}" if e["fee"] else "") + (f"\n{e['url']}" if e["url"] else "")
        L += ["BEGIN:VEVENT", f"UID:{uuid.uuid5(uuid.NAMESPACE_URL, 'm6/' + e['date'] + '/' + e['title'])}@m6group.net", f"DTSTAMP:{stamp}",
              f"DTSTART;VALUE=DATE:{d0:%Y%m%d}", f"DTEND;VALUE=DATE:{d0 + timedelta(days=1):%Y%m%d}",
              f"SUMMARY:{_esc(('✓ ' if e['done'] else '') + pre + 'M6: ' + e['title'])}", f"DESCRIPTION:{_esc(desc.strip())}",
              f"CATEGORIES:{_esc(e['cat'])}", "TRANSP:TRANSPARENT"]
        if e["applies"] == "Active" and not e["done"]:
            for t in ("-P30D", "-P7D"):
                L += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(e['title'])}", f"TRIGGER:{t}", "END:VALARM"]
        L.append("END:VEVENT")
    L.append("END:VCALENDAR")
    return "\r\n".join(L) + "\r\n"


def main():
    url = getattr(C, "CALENDAR_SHEET", "")
    if not url:
        print("calendar: CALENDAR_SHEET not set; keeping docs/calendar.json")
        return
    today = datetime.now(ET).date()
    try:
        ev = parse(_get(url), today)
    except Exception as e:  # noqa: BLE001  keep the last good calendar if Zoho hiccups
        print("calendar: fetch/parse failed, keeping previous:", e)
        return
    if not ev:
        print("calendar: 0 events parsed; keeping previous")
        return
    path = os.path.join(C.DOCS, "calendar.json")
    try:
        prev = json.load(open(path))
    except Exception:  # noqa: BLE001
        prev = {}
    if prev.get("events") == ev:
        print("calendar: unchanged")
        return
    json.dump({"updated": today.isoformat(), "source": "Zoho sheet", "events": ev}, open(path, "w"), indent=1)
    open(os.path.join(C.DOCS, "M6_Compliance_Calendar.ics"), "w", newline="").write(ics(ev))
    print(f"calendar: {len(ev)} events written")


if __name__ == "__main__":
    main()
