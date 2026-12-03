"""Pull the published Zoho task sheets and write docs/tasks.json (runs hourly; the page picks this week)."""
import csv
import io
import json
import os
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import config as C
from .fetch import _get

ET = ZoneInfo("America/New_York")
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _date(txt, today):
    """'Nov 17' (no year) -> the date closest to today; also accepts 2026-11-17 and 11/17/2026."""
    t = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+", "", (txt or "").strip(), flags=re.I)   # "Fri Nov 20"
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t)
    if m:
        mo, d, y = int(m[1]), int(m[2]), m[3]
    else:
        m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,?\s*(\d{4}))?", t)
        if not m or m[1].lower() not in MONTHS:
            return None
        mo, d, y = MONTHS[m[1].lower()], int(m[2]), m[3]
    if y:
        y = int(y)
        return date(y + 2000 if y < 100 else y, mo, d)
    cands = [date(today.year + k, mo, d) for k in (-1, 0, 1)]
    return min(cands, key=lambda x: abs((x - today).days))


def _cat(txt, default):
    t = (txt or "").lower()
    if "acq" in t or "research" in t:
        return C.TASK_CATEGORIES[0]
    if "fin" in t or "admin" in t or "legal" in t or "account" in t:
        return C.TASK_CATEGORIES[1]
    if "market" in t or "brand" in t:
        return C.TASK_CATEGORIES[2]
    return default


def parse(txt, src, today):
    rows = list(csv.reader(io.StringIO(txt)))
    hi = next((i for i, r in enumerate(rows) if any(c.strip().lower() == "task" for c in r)), None)
    if hi is None:
        raise RuntimeError("no 'Task' header row found")
    head = [c.strip().lower() for c in rows[hi]]
    col = lambda *names: next((head.index(n) for n in names if n in head), None)   # noqa: E731
    ci = {"status": col("status", "done"), "date": col("date", "do by", "due", "due date", "due by"), "week": col("week of", "week"),
          "prio": col("priority"), "task": col("task"),
          "id": col("task id", "id"), "notes": col("my notes", "notes"), "cat": col("category", "area", "team"),
          "owner": col("owner", "who", "assigned to")}
    get = lambda r, k: r[ci[k]].strip() if ci[k] is not None and ci[k] < len(r) else ""   # noqa: E731
    out, progress = [], None
    for r in rows[:hi]:
        line = " ".join(r)
        m = re.search(r"(\d+)\s+of\s+(\d+)\s+tasks", line)
        if m:
            progress = {"done": int(m[1]), "total": int(m[2])}
    for r in rows[hi + 1:]:
        task, d = get(r, "task"), _date(get(r, "date"), today) or _date(get(r, "week"), today)
        if not task or not d:
            continue
        st = get(r, "status").lower()
        out.append({"date": d.isoformat(), "task": task, "id": get(r, "id"), "notes": get(r, "notes"),
                    "owner": get(r, "owner") or src.get("owner", ""), "prio": get(r, "prio"), "done": st in ("done", "yes", "y", "x", "true", "✓", "complete", "completed"),
                    "off": task.upper().startswith("OFF"), "cat": _cat(get(r, "cat"), src["category"]), "src": src["name"]})
    return out, progress


def parse_milestones(txt, today):
    rows = list(csv.reader(io.StringIO(txt)))
    hi = next((i for i, r in enumerate(rows) if any(c.strip().lower() == "title" for c in r)), None)
    if hi is None:
        raise RuntimeError("no 'Title' header row found")
    head = [c.strip().lower() for c in rows[hi]]
    col = lambda *n: next((head.index(x) for x in n if x in head), None)   # noqa: E731
    ci = {"date": col("date"), "time": col("time"), "type": col("task", "type"), "title": col("title"),
          "desc": col("description", "details"), "done": col("completed", "done", "status")}
    get = lambda r, k: r[ci[k]].strip() if ci[k] is not None and ci[k] < len(r) else ""   # noqa: E731
    out = []
    for r in rows[hi + 1:]:
        d, title = _date(get(r, "date"), today), get(r, "title")
        if not d or not title:
            continue
        typ = get(r, "type").strip().title() or "Meeting"
        out.append({"date": d.isoformat(), "time": get(r, "time"), "type": typ, "title": title, "desc": get(r, "desc"),
                    "done": get(r, "done").lower() in ("yes", "y", "done", "x", "true", "✓", "complete", "completed")})
    return out


def main():
    now = datetime.now(ET)
    tasks, status, prog = [], {}, {}
    path = os.path.join(C.DOCS, "tasks.json")
    try:
        prev = json.load(open(path)) if os.path.exists(path) else {}
    except ValueError:
        prev = {}
    for src in C.TASK_SOURCES:
        try:
            t, p = parse(_get(src["url"]), src, now.date())
            tasks += t
            prog[src["name"]] = p
            status[src["name"]] = {"fresh": True, "error": None, "n": len(t)}
        except Exception as e:  # noqa: BLE001 - keep this sheet's last good copy so its tasks don't vanish
            old_t = [x for x in prev.get("tasks", []) if x.get("src") == src["name"]]
            tasks += old_t
            if src["name"] in prev.get("progress", {}):
                prog[src["name"]] = prev["progress"][src["name"]]
            status[src["name"]] = {"fresh": False, "error": str(e)[:200], "n": len(old_t)}
    weekms = None
    if getattr(C, "MILESTONE_SHEET", ""):
        try:
            weekms = parse_milestones(_get(C.MILESTONE_SHEET), now.date())
            status["This Week milestones"] = {"fresh": True, "error": None, "n": len(weekms)}
        except Exception as e:  # noqa: BLE001
            weekms = prev.get("weekms")
            status["This Week milestones"] = {"fresh": False, "error": str(e)[:200]}
    if tasks:                                       # formation items: done before the checklists began
        tasks += [{"date": C.FORMATION_DATE, "task": t, "id": "", "notes": "", "owner": "", "prio": "", "done": True,
                   "off": False, "cat": cat, "src": "Business formation"} for t, cat in C.FORMATION_DONE]
    if not tasks and os.path.exists(path):          # every source failed: keep the last good copy, note the error
        old = json.load(open(path))
        old["status"] = status
        tasks, prog = old.get("tasks", []), old.get("progress", {})
    out = {"updated": now.isoformat(timespec="minutes"), "categories": C.TASK_CATEGORIES, "tasks": tasks,
           "progress": prog, "status": status, "plan": C.PLAN, "milestones": C.MILESTONES,
           "people": C.PEOPLE, "aliases": C.PEOPLE_ALIASES, "weekms": weekms}
    if os.path.exists(path):                       # unchanged sheet: leave the file alone so nothing is committed
        try:
            old = json.load(open(path))
            if all(old.get(k) == out[k] for k in ("tasks", "progress", "status", "categories", "plan", "milestones", "people", "aliases", "weekms")):
                print("no change")
                return
        except ValueError:
            pass
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, path)
    print(f"{len(tasks)} tasks |", {k: v["fresh"] for k, v in status.items()})


if __name__ == "__main__":
    main()
