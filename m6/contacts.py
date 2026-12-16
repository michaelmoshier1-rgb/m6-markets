"""Pull the Notion contacts database and write docs/contacts.json (runs with the hourly tasks job)."""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C

ET = ZoneInfo("America/New_York")
API = "https://api.notion.com/v1/databases/{db}/query"


def _query(db, token):
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        req = urllib.request.Request(API.format(db=db.replace("-", "")), data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                js = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Notion HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        rows += js.get("results", [])
        if not js.get("has_more"):
            return rows
        cursor = js.get("next_cursor")


def _get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Notion HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")


def find_db(page_id, token):
    """The id may be the M6 Acquisitions page: look inside it (and one level of sub-pages) for the contacts database."""
    seen, queue = [], [page_id]
    for _ in range(2):
        nxt = []
        for pid in queue:
            cursor = None
            while True:
                js = _get(f"https://api.notion.com/v1/blocks/{pid}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""), token)
                for b in js.get("results", []):
                    if b.get("type") == "child_database":
                        seen.append((b["child_database"].get("title", ""), b["id"]))
                    elif b.get("has_children") and b.get("type") in ("child_page", "column_list", "column", "toggle", "synced_block"):
                        nxt.append(b["id"])
                if not js.get("has_more"):
                    break
                cursor = js.get("next_cursor")
        hit = [x for x in seen if any(w in x[0].lower() for w in ("contact", "people", "crm", "network", "relationship"))]
        if hit:
            return hit[0][1]
        queue = nxt
    raise RuntimeError("no contacts database found on that page; databases seen: " + ", ".join(t for t, _ in seen)[:150])


def _text(parts):
    return "".join(p.get("plain_text", "") for p in parts or []).strip()


_TITLES = {}


def _title_of(page_id, token):
    """Name of a related page (a market or neighborhood), cached per run."""
    if page_id not in _TITLES:
        try:
            pg = _get(f"https://api.notion.com/v1/pages/{page_id}", token)
            _TITLES[page_id] = next((_text(q.get("title")) for q in (pg.get("properties") or {}).values() if q.get("type") == "title"), "")
        except RuntimeError:
            _TITLES[page_id] = ""
    return _TITLES[page_id]


def _value(p):
    t = p.get("type")
    v = p.get(t)
    if t == "relation":
        return "; ".join(n for n in (_title_of(x.get("id", ""), C.NOTION_TOKEN) for x in v or []) if n)
    if t in ("title", "rich_text"):
        return _text(v)
    if t in ("select", "status"):
        return (v or {}).get("name", "")
    if t == "multi_select":
        return ", ".join(x.get("name", "") for x in v or [])
    if t == "date":
        return (v or {}).get("start", "") or ""
    if t in ("number", "url", "email", "phone_number", "created_time", "last_edited_time"):
        return "" if v is None else str(v)
    if t == "checkbox":
        return "Yes" if v else ""
    if t == "people":
        return ", ".join(x.get("name", "") for x in v or [] if x.get("name"))
    if t == "formula":
        f = v or {}
        return str(f.get(f.get("type"), "") or "")
    return ""


def hidden(name, typ):
    n = name.lower()
    return typ in C.CONTACT_HIDE_TYPES or any(w in n for w in C.CONTACT_HIDE_WORDS)


def main():
    path = os.path.join(C.DOCS, "contacts.json")
    now = datetime.now(ET)
    try:
        if not (C.NOTION_TOKEN and C.NOTION_CONTACTS_DB):
            raise RuntimeError("NOTION_TOKEN / NOTION_CONTACTS_DB secrets not set")
        try:
            rows = _query(C.NOTION_CONTACTS_DB, C.NOTION_TOKEN)
        except RuntimeError as e:                    # given a page, not the database itself
            if "HTTP 400" not in str(e) and "HTTP 404" not in str(e):
                raise
            rows = _query(find_db(C.NOTION_CONTACTS_DB, C.NOTION_TOKEN), C.NOTION_TOKEN)
        fields, out = [], []
        for r in rows:
            rec, title = {}, ""
            for name, p in (r.get("properties") or {}).items():
                if p.get("type") == "title":
                    title = _value(p)
                    continue
                if hidden(name, p.get("type")):
                    continue
                v = _value(p)
                if v:
                    rec[name] = v
                    if name not in fields:
                        fields.append(name)
            if title:
                out.append({"name": title, "f": rec, "edited": r.get("last_edited_time", "")[:10]})
        out.sort(key=lambda x: x["name"].lower())
        doc = {"updated": now.isoformat(timespec="minutes"), "fields": fields, "contacts": out, "error": None}
    except Exception as e:  # noqa: BLE001
        old = json.load(open(path)) if os.path.exists(path) else {"fields": [], "contacts": []}
        doc = dict(old, error=str(e)[:200])
    if os.path.exists(path):
        try:
            old = json.load(open(path))
            if all(old.get(k) == doc.get(k) for k in ("fields", "contacts", "error")):
                print("contacts: no change")
                return
        except ValueError:
            pass
    with open(path + ".tmp", "w") as f:
        json.dump(doc, f, indent=1)
    os.replace(path + ".tmp", path)
    print(f"contacts: {len(doc['contacts'])} | error: {doc.get('error')}")


if __name__ == "__main__":
    main()
