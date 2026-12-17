"""Copy the Morning Brief data from Notion into docs/brief.json (runs with the hourly tasks job).

The morning brief task writes the day's brief JSON into the code block(s) of the Notion page
"Morning Brief Data". Daily writes carry only the newest Buy index history entries, so this merges
buyindex.history with the history already in docs/brief.json (by date, newest wins, last 365 kept).
"""
import json
import os
import sys

from .contacts import _get

PAGE = os.environ.get("NOTION_BRIEF_PAGE", "") or "43966966b35381e6b94cc44133ab9a74"
OUT = "docs/brief.json"


def _code_text(page_id, token):
    parts, cursor = [], None
    while True:
        js = _get(f"https://api.notion.com/v1/blocks/{page_id}/children?page_size=100"
                  + (f"&start_cursor={cursor}" if cursor else ""), token)
        for b in js.get("results", []):
            if b.get("type") == "code":
                parts.append("".join(t.get("plain_text", "") for t in b["code"].get("rich_text", [])))
        if not js.get("has_more"):
            return "".join(parts)
        cursor = js.get("next_cursor")


def main():
    token = os.environ.get("NOTION_TOKEN", "")
    if not token:
        print("brief: NOTION_TOKEN not set; skipping")
        return
    try:
        new = json.loads(_code_text(PAGE.replace("-", ""), token) or "{}")
    except Exception as e:  # keep the hourly job running if the page is missing or mid-write
        print(f"brief: could not read Notion page: {e}")
        return
    if not isinstance(new, dict) or not new.get("date") or not new.get("headline"):
        print("brief: no brief on the Notion page yet; skipping")
        return
    old = {}
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT))
        except Exception:
            old = {}
    if old.get("date", "") > new["date"]:
        print(f"brief: docs/brief.json ({old['date']}) is newer than Notion ({new['date']}); skipping")
        return
    hist = {h["d"]: h for h in (old.get("buyindex") or {}).get("history", []) if h.get("d")}
    for h in (new.get("buyindex") or {}).get("history", []):
        if h.get("d"):
            hist[h["d"]] = h
    if "buyindex" in new:
        new["buyindex"]["history"] = [hist[d] for d in sorted(hist)][-365:]
    # Learning topic: keep a running log of past topics (by date) so the brief never repeats one,
    # and keep today's topic if the Notion write for the same day didn't include one.
    if not new.get("learning") and old.get("learning") and old.get("date") == new["date"]:
        new["learning"] = old["learning"]
    log = {x["d"]: x for x in old.get("learned", []) if x.get("d")}
    for x in new.get("learned", []):
        if x.get("d"):
            log[x["d"]] = x
    if (new.get("learning") or {}).get("topic"):
        log[new["date"]] = {"d": new["date"], "t": new["learning"]["topic"]}
    if log:
        new["learned"] = [log[d] for d in sorted(log)]
    txt = json.dumps(new, ensure_ascii=False, indent=1) + "\n"
    if os.path.exists(OUT) and open(OUT).read() == txt:
        print("brief: unchanged")
        return
    with open(OUT, "w") as f:
        f.write(txt)
    print(f"brief: wrote {OUT} for {new['date']} ({len(hist)} index days)")


if __name__ == "__main__":
    sys.exit(main())
