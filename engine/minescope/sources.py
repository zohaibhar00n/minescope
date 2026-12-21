"""Source registry and readers for RSS/Atom feeds, Crossref and HTML listing pages."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
from bs4 import BeautifulSoup

from .extract import _parse_dt
from .http import Fetcher, FetchError
from .settings import Settings
from .util import clean_url, host_of, iso, normalize_space, normalize_url, now_utc, read_json, stable_id, write_json

log = logging.getLogger(__name__)

GOV_ACADEMIC_SUFFIX = re.compile(
    r"(\.gov|\.gov\.[a-z]{2}|\.go\.[a-z]{2}|\.gc\.ca|\.edu|\.edu\.[a-z]{2}|\.ac\.[a-z]{2}|\.europa\.eu|\.int)$")


@dataclass
class Source:
    id: str
    name: str
    publisher: str
    category: str
    url: str
    method: str
    feed: str
    tier: str
    reliability: int
    discovery_only: bool = False
    keywords: list[str] = field(default_factory=list)
    link_pattern: str | None = None
    follow_domains: list[str] = field(default_factory=list)
    restrictions: str = ""

    @property
    def domain(self) -> str:
        return host_of(self.url)


@dataclass
class Item:
    id: str
    source_id: str
    title: str
    url: str
    published: datetime | None
    summary: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def load_sources(settings: Settings) -> list[Source]:
    reg = settings.registry
    defaults = reg.get("defaults", {})
    out = []
    ids = set()
    for raw in reg["sources"]:
        d = {**defaults, **raw}
        if d.get("enabled") is False:
            continue
        if d["id"] in ids:
            raise ValueError(f"duplicate source id {d['id']}")
        ids.add(d["id"])
        if d["category"] not in settings.category_keys:
            raise ValueError(f"source {d['id']}: unknown category {d['category']}")
        if d["method"] not in ("rss", "atom", "crossref", "html"):
            raise ValueError(f"source {d['id']}: unknown method {d['method']}")
        out.append(Source(
            id=d["id"], name=d["name"], publisher=d["publisher"], category=d["category"], url=d["url"],
            method=d["method"], feed=d["feed"], tier=d["tier"], reliability=int(d["reliability"]),
            discovery_only=bool(d.get("discovery_only", False)), keywords=[k.lower() for k in d.get("keywords", [])],
            link_pattern=d.get("link_pattern"), follow_domains=d.get("follow_domains", []),
            restrictions=d.get("restrictions", "")))
    return out


def official_domains(settings: Settings, sources: list[Source]) -> set[str]:
    doms = {s.domain.removeprefix("www.") for s in sources if s.tier == "primary"}
    doms.update(d.lower().removeprefix("www.") for d in settings.institution_domains)
    return doms


def is_official_url(url: str, official: set[str]) -> bool:
    host = host_of(url).removeprefix("www.")
    if not host:
        return False
    if GOV_ACADEMIC_SUFFIX.search(host):
        return True
    return any(host == d or host.endswith("." + d) for d in official)


def _matches_keywords(src: Source, *texts: str) -> bool:
    if not src.keywords:
        return True
    blob = " ".join(texts).lower()
    return any(k in blob for k in src.keywords)


def _item(src: Source, title: str, url: str, published: datetime | None, summary: str = "", **extra) -> Item:
    url = clean_url(url)
    return Item(id=stable_id(normalize_url(url)), source_id=src.id, title=normalize_space(title), url=url,
                published=published, summary=normalize_space(summary)[:600], extra=extra)


def read_feed(src: Source, fetcher: Fetcher) -> list[Item]:
    page = fetcher.get(src.feed, accept="application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.9,*/*;q=0.5")
    if not page.ok:
        raise FetchError(f"HTTP {page.status}")
    parsed = feedparser.parse(page.text)
    if parsed.bozo and not parsed.entries:
        raise FetchError(f"unparseable feed: {parsed.bozo_exception}")
    items = []
    for e in parsed.entries:
        link = e.get("link") or ""
        if not link:
            continue
        pub = None
        for key in ("published", "updated", "created"):
            if e.get(key):
                pub = _parse_dt(e.get(key))
                if pub:
                    break
        summary = BeautifulSoup(e.get("summary", "") or "", "html.parser").get_text(" ", strip=True)
        title = e.get("title", "")
        if _matches_keywords(src, title, summary):
            items.append(_item(src, title, link, pub, summary))
    return items


def read_crossref(src: Source, fetcher: Fetcher, since: datetime) -> list[Item]:
    issn = src.feed.split(":", 1)[1]
    params = {
        "filter": f"from-pub-date:{since.date().isoformat()},type:journal-article",
        "sort": "published", "order": "desc", "rows": "40",
        "select": "DOI,title,author,published,container-title,URL,type",
    }
    page = fetcher.get(f"https://api.crossref.org/journals/{issn}/works", params=params,
                       accept="application/json", check_robots=False)
    if not page.ok:
        raise FetchError(f"HTTP {page.status}")
    import json
    data = json.loads(page.text)
    items = []
    for w in data.get("message", {}).get("items", []):
        title = " ".join(w.get("title") or [])
        if not title:
            continue
        parts = (w.get("published") or {}).get("date-parts") or [[]]
        p = parts[0]
        pub = datetime(p[0], p[1] if len(p) > 1 else 1, p[2] if len(p) > 2 else 1, tzinfo=timezone.utc) if p else None
        authors = [" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in (w.get("author") or [])]
        journal = " ".join(w.get("container-title") or [])
        url = f"https://doi.org/{w['DOI']}"
        if _matches_keywords(src, title):
            items.append(_item(src, title, url, pub, "", doi=w["DOI"], authors=authors[:6],
                               n_authors=len(authors), journal=journal))
    return items


OPPORTUNITY_WORDS = re.compile(r"(scholarship|studentship|phd|doctoral|fellowship|bursary|award|grant|funded|funding|master|msc|"
                               r"graduate|trainee|internship|intern|vacanc|position|job|career opportunit|recruit|programme|program)", re.I)
NAV_WORDS = re.compile(r"^(contact|about|home|why study|who can apply|find a course|financial resources|news|events|faq|"
                       r"apply now|learn more|read more|login|sign in)", re.I)


def read_html_listing(src: Source, fetcher: Fetcher) -> list[Item]:
    page = fetcher.get(src.feed)
    if not page.ok:
        raise FetchError(f"HTTP {page.status}")
    soup = BeautifulSoup(page.text, "html.parser")
    pattern = re.compile(src.link_pattern) if src.link_pattern else None
    from urllib.parse import urljoin
    seen, items = set(), []
    for a in soup.find_all("a", href=True):
        url = urljoin(page.url, a["href"].strip()).split("#")[0]
        text = normalize_space(a.get_text(" ", strip=True))
        if len(text) < 12 or url in seen:
            continue
        if pattern and not pattern.match(url):
            continue
        if not pattern and host_of(url) != host_of(page.url):
            continue
        seen.add(url)
        if NAV_WORDS.match(text):
            continue
        if src.category in ("scholarships", "careers") and not OPPORTUNITY_WORDS.search(text):
            continue
        text = re.sub(r"\s*(Learn more|Read more)$", "", text)
        if _matches_keywords(src, text):
            items.append(_item(src, text, url, None, ""))
    return items


def read_source(src: Source, fetcher: Fetcher, since: datetime) -> list[Item]:
    if src.method in ("rss", "atom"):
        return read_feed(src, fetcher)
    if src.method == "crossref":
        return read_crossref(src, fetcher, since)
    return read_html_listing(src, fetcher)


class SourceStatus:
    """Live health record per source, stored in data/source_status.json."""

    def __init__(self, settings: Settings):
        self.path = settings.path("data", "source_status.json")
        self.data: dict[str, dict] = read_json(self.path, {})

    def record(self, src: Source, ok: bool, count: int = 0, error: str = "") -> None:
        r = self.data.setdefault(src.id, {"name": src.name, "failures_in_a_row": 0})
        r["name"] = src.name
        r["last_checked"] = iso(now_utc())
        if ok:
            r["last_success"] = iso(now_utc())
            r["failures_in_a_row"] = 0
            r["last_item_count"] = count
            r.pop("last_error", None)
        else:
            r["failures_in_a_row"] = int(r.get("failures_in_a_row", 0)) + 1
            r["last_error"] = error[:300]

    def is_suspended(self, src: Source) -> bool:
        """After 7 failures in a row a source is only retried once a week, to stay polite."""
        r = self.data.get(src.id)
        if not r or r.get("failures_in_a_row", 0) < 7:
            return False
        last = _parse_dt(r.get("last_checked"))
        return bool(last and now_utc() - last < timedelta(days=7))

    def save(self) -> None:
        write_json(self.path, self.data)
