"""Daily maintenance of published content.

- closes opportunities whose deadline has passed
- re-checks official opportunity pages: link health, changed deadlines
- checks source links of published articles (a rotating share each day)
- finds near-duplicate articles
- refreshes related-article links
- flags technical guides that have not been reviewed for a year
Every factual change is written to the article's update history and to data/history/.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from .extract import parse_html
from .facts import extract_opportunity
from .http import Fetcher, FetchError
from .quality import _plain
from .settings import Settings
from .store import ArticleFile, Store
from .util import iso, now_utc, read_json, shingles, write_json

log = logging.getLogger(__name__)


def _d(v: Any) -> date | None:
    if not v or v == "unknown":
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def add_change(store: Store, a: ArticleFile, field: str, old: Any, new: Any, note: str, when: datetime) -> None:
    a.fm.setdefault("changelog", []).append({"date": iso(when), "note": note})
    a.fm["updated"] = iso(when)
    store.record_history(a.content_id, field, old, new, note)


def run_maintenance(settings: Settings, fetcher: Fetcher, store: Store, *, check_remote: bool = True,
                    link_share: int = 7) -> dict[str, Any]:
    now = now_utc()
    today = now.date()
    report: dict[str, Any] = {"closed": [], "deadline_changes": [], "unreachable": [], "rechecked": 0,
                              "broken_source_links": [], "duplicates": [], "related_updated": 0, "review_due": []}
    link_state_p = settings.path("data", "state", "linkcheck.json")
    link_state: dict[str, dict] = read_json(link_state_p, {})
    articles = store.all_articles()

    for a in articles:
        changed = False
        o = a.fm.get("opportunity")
        if o:
            dl = _d(o.get("deadline"))
            # 1) deadline passed -> closed
            if dl and dl < today and o.get("status") != "closed":
                old = o.get("status")
                o["status"] = "closed"
                add_change(store, a, "opportunity.status", old, "closed",
                           f"Marked closed: the deadline of {dl.isoformat()} has passed.", now)
                report["closed"].append(a.content_id)
                changed = True
            # 2) re-check official page for open/upcoming/unverified listings
            if check_remote and o.get("status") in ("open", "upcoming", "unverified"):
                last = o.get("lastChecked")
                due = True
                if last:
                    try:
                        due = now - datetime.fromisoformat(str(last).replace("Z", "+00:00")) >= timedelta(hours=20)
                    except ValueError:
                        due = True
                if due:
                    url = o.get("applyUrl")
                    rec = link_state.setdefault(url, {"fails": 0})
                    try:
                        page = fetcher.get(url)
                        ok = page.ok
                    except FetchError as e:
                        page, ok = None, False
                        rec["last_error"] = str(e)[:200]
                    report["rechecked"] += 1
                    if not ok:
                        rec["fails"] = int(rec.get("fails", 0)) + 1
                        if rec["fails"] >= 2 and o.get("status") != "unverified":
                            old = o["status"]
                            o["status"] = "unverified"
                            add_change(store, a, "opportunity.status", old, "unverified",
                                       "The official page could not be reached on two daily checks, so this listing is marked unverified until it can be confirmed again.", now)
                            report["unreachable"].append(a.content_id)
                            changed = True
                    else:
                        rec["fails"] = 0
                        doc = parse_html(page.text, page.url)
                        opp = extract_opportunity(doc, organisation=o.get("organisation", ""), today=today, apply_url=url)
                        new_dl = opp.deadline
                        if new_dl and new_dl != o.get("deadline") and len([d for d in opp.deadline_candidates if d >= today.isoformat()]) <= 1:
                            old = o.get("deadline")
                            o["deadline"] = new_dl
                            o["status"] = opp.status
                            add_change(store, a, "opportunity.deadline", old, new_dl,
                                       f"Deadline changed from {old} to {new_dl} according to the official page.", now)
                            report["deadline_changes"].append({"id": a.content_id, "old": old, "new": new_dl})
                        elif o.get("status") == "unverified" and o.get("deadline") and opp.deadline == o.get("deadline"):
                            o["status"] = opp.status
                            add_change(store, a, "opportunity.status", "unverified", opp.status,
                                       "The official page is reachable again and still shows the same deadline.", now)
                        o["lastChecked"] = iso(now)
                        a.fm["lastVerified"] = iso(now)
                        changed = True
        if changed:
            store.save_article(a)

    # 3) rotating source-link check (1/link_share of articles per day)
    if check_remote and articles:
        day = today.toordinal()
        for i, a in enumerate(articles):
            if i % link_share != day % link_share:
                continue
            for s in a.fm.get("sources") or []:
                st = fetcher.check_link(s["url"])
                if not (isinstance(st, int) and st < 400):
                    report["broken_source_links"].append({"id": a.content_id, "url": s["url"], "status": st})

    # 4) near-duplicates
    sh = {a.content_id: shingles(_plain(a.body), 5) for a in articles if not a.fm.get("test")}
    ids = list(sh)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            x, y = sh[ids[i]], sh[ids[j]]
            if x and y:
                sim = len(x & y) / len(x | y)
                if sim > 0.5:
                    report["duplicates"].append({"a": ids[i], "b": ids[j], "similarity": round(sim, 2)})

    # 5) related links
    for a in articles:
        tags = set(a.fm.get("tags") or [])
        scored = []
        for b in articles:
            if b is a or (b.fm.get("test") and not a.fm.get("test")):
                continue
            sc = 2 * len(tags & set(b.fm.get("tags") or [])) + (1 if b.fm.get("category") == a.fm.get("category") else 0)
            if sc >= 2:
                scored.append((sc, str(b.fm.get("date", "")), b.content_id))
        scored.sort(reverse=True)
        rel = [c for _, _, c in scored[:3]]
        if rel and rel != a.fm.get("related"):
            a.fm["related"] = rel
            store.save_article(a)
            report["related_updated"] += 1

    # 6) technical content due for review
    for a in articles:
        if a.fm.get("type") == "guide":
            ref = a.fm.get("updated") or a.fm.get("date")
            try:
                when = datetime.fromisoformat(str(ref).replace("Z", "+00:00"))
                if now - when > timedelta(days=365):
                    report["review_due"].append(a.content_id)
            except ValueError:
                pass

    write_json(link_state_p, link_state)
    return report
