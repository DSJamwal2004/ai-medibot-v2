"""Check every knowledge-base source link and repair the dead ones.

MedQuAD's URLs date from 2017 and many NIH pages have since moved or been retired. For each source:

* still works -> keep it (if it redirects to a new NIH/CDC address, store that)
* dead        -> link to a MedlinePlus search for the document's title

Archived copies were considered and rejected: web.archive.org did not accept connections from the
network the check was run on, so a MedlinePlus search is the replacement that opens everywhere.

CDC answers scripts with 403 even for live pages. Re-check those in a browser before applying: in the
2026-12-13 run, 6 of the 59 CDC links still worked or had moved and were corrected in the CSV by hand.

Two steps, so the network check runs once and its result can be applied to several databases:

  python -m app.scripts.fix_source_links check --out links.csv [--limit 50] [--workers 6]
  python -m app.scripts.fix_source_links apply links.csv          # uses DATABASE_URL

`apply` only changes a row whose current URL still equals the checked one, so it is safe to re-run.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urlsplit

import httpx

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
TRUSTED_HOSTS = ("nih.gov", "cdc.gov", "medlineplus.gov", "cancer.gov", "hhs.gov", "nlm.nih.gov")
SEARCH_PREFIX = "https://vsearch.nlm.nih.gov/vivisimo/cgi-bin/query-meta?v%3Aproject=medlineplus&query="
_NOT_FOUND = re.compile(r"<title>[^<]*(not\s+found|404|page\s+(does\s+not|doesn'?t)\s+exist)[^<]*</title>", re.I)
FIELDS = ["external_id", "title", "old_url", "status", "final_url", "action", "new_url"]


def _trusted(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in TRUSTED_HOSTS)


def classify(old_url: str, status: int, final_url: str, body_head: str) -> str:
    """'ok', 'moved' or 'dead' for a fetched link (status 0 = network error)."""
    if status != 200 or _NOT_FOUND.search(body_head or ""):
        return "dead"
    old, new = urlsplit(old_url), urlsplit(final_url)
    # A deep link that lands on a site's home page is a soft 404.
    if new.path.strip("/") == "" and old.path.strip("/") != "":
        return "dead"
    if final_url.rstrip("/") == old_url.rstrip("/"):
        return "ok"
    return "moved" if _trusted(final_url) else "dead"


def search_url(title: str) -> str:
    return SEARCH_PREFIX + quote(title)


def _fetch(client: httpx.Client, url: str) -> tuple[int, str, str]:
    try:
        with client.stream("GET", url) as r:
            head = ""
            if "html" in r.headers.get("content-type", ""):
                for chunk in r.iter_text():
                    head += chunk
                    if len(head) > 20_000:
                        break
            return r.status_code, str(r.url), head
    except httpx.HTTPError:
        return 0, url, ""


def check(out: str, limit: int, workers: int) -> None:
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import DocumentSource

    with SessionLocal() as db:
        q = select(DocumentSource.external_id, DocumentSource.title, DocumentSource.url).where(
            DocumentSource.kind == "medquad", DocumentSource.url.is_not(None)).order_by(DocumentSource.id)
        rows = db.execute(q.limit(limit) if limit else q).all()
    print(f"checking {len(rows)} links with {workers} workers", flush=True)

    web = httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=25)
    t0 = time.time()

    def one(row) -> dict:
        ext_id, title, url = row
        status, final, head = _fetch(web, url)
        action = classify(url, status, final, head)
        new_url = ""
        if action == "moved":
            new_url = final
        elif action == "dead":
            action, new_url = "search", search_url(title)
        return {"external_id": ext_id, "title": title, "old_url": url, "status": status,
                "final_url": final, "action": action, "new_url": new_url}

    # Each result is written as soon as it is known, so an interrupted run resumes where it stopped.
    done: set[str] = set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = {r["external_id"] for r in csv.DictReader(f)}
    todo = [r for r in rows if r[0] not in done]
    print(f"{len(done)} already checked, {len(todo)} to go", flush=True)

    new_file = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=workers) as pool:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for i, fut in enumerate(as_completed([pool.submit(one, r) for r in todo]), start=1):
            w.writerow(fut.result())
            f.flush()
            if i % 100 == 0:
                print(f"  {i}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)

    counts: dict[str, int] = {}
    with open(out, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            counts[r["action"]] = counts.get(r["action"], 0) + 1
    print(f"done in {time.time() - t0:.0f}s: {counts} -> {out}", flush=True)


def apply(path: str) -> None:
    from sqlalchemy import update

    from app.db.session import SessionLocal
    from app.models import DocumentSource

    changed = skipped = 0
    with open(path, encoding="utf-8") as f, SessionLocal() as db:
        for r in csv.DictReader(f):
            if r["action"] == "ok" or not r["new_url"]:
                continue
            res = db.execute(update(DocumentSource)
                             .where(DocumentSource.external_id == r["external_id"], DocumentSource.url == r["old_url"])
                             .values(url=r["new_url"][:1000]))
            if res.rowcount:
                changed += 1
            else:
                skipped += 1
        db.commit()
    print(f"updated {changed} links ({skipped} skipped: already changed or missing)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--out", required=True)
    c.add_argument("--limit", type=int, default=0)
    c.add_argument("--workers", type=int, default=6)
    a = sub.add_parser("apply")
    a.add_argument("csv")
    args = parser.parse_args()
    if args.cmd == "check":
        check(args.out, args.limit, args.workers)
    else:
        apply(args.csv)


if __name__ == "__main__":
    main()
