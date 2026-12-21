"""Turns an HTML page into clean text, metadata and links."""
from __future__ import annotations

import json
import re
import warnings

from bs4 import XMLParsedAsHTMLWarning
from dateutil import tz as _tz

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
TZINFOS = {"EST": _tz.gettz("America/New_York"), "EDT": _tz.gettz("America/New_York"),
           "CST": _tz.gettz("America/Chicago"), "CDT": _tz.gettz("America/Chicago"),
           "MST": _tz.gettz("America/Denver"), "MDT": _tz.gettz("America/Denver"),
           "PST": _tz.gettz("America/Los_Angeles"), "PDT": _tz.gettz("America/Los_Angeles"),
           "BST": _tz.gettz("Europe/London"), "CET": _tz.gettz("Europe/Paris"), "CEST": _tz.gettz("Europe/Paris"),
           "AEST": _tz.gettz("Australia/Sydney"), "AEDT": _tz.gettz("Australia/Sydney"), "PKT": _tz.gettz("Asia/Karachi")}
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from dateutil import parser as dateparser

from .util import normalize_space

DROP_TAGS = ["script", "style", "noscript", "nav", "footer", "header", "form", "aside", "svg", "iframe", "button"]
DROP_CLASS_RE = re.compile(r"(cookie|consent|newsletter|share|social|breadcrumb|related|sidebar|menu|navbar|subscribe|advert|promo)", re.I)


@dataclass
class Document:
    url: str
    title: str
    text: str
    published: datetime | None = None
    modified: datetime | None = None
    canonical: str | None = None
    links: list[tuple[str, str]] = field(default_factory=list)   # (absolute url, anchor text)
    description: str = ""
    site_name: str = ""


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = dateparser.parse(value, fuzzy=False, tzinfos=TZINFOS)
    except (ValueError, OverflowError, TypeError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _jsonld_dates(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    pub = mod = None
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                pub = pub or item.get("datePublished")
                mod = mod or item.get("dateModified")
                for v in item.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(item, list):
                stack.extend(item)
    return pub, mod


def parse_html(html: str, url: str) -> Document:
    soup = BeautifulSoup(html, "html.parser")

    def meta(*names: str) -> str | None:
        for n in names:
            tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if tag and tag.get("content"):
                return tag["content"].strip()
        return None

    title = meta("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else "")
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        title = h1.get_text(" ", strip=True)
    description = meta("description", "og:description") or ""
    site_name = meta("og:site_name") or ""
    ld_pub, ld_mod = _jsonld_dates(soup)
    pub = _parse_dt(meta("article:published_time", "datePublished", "pubdate", "dc.date", "DC.date.issued", "citation_publication_date") or ld_pub)
    if pub is None:
        t = soup.find("time", attrs={"datetime": True})
        pub = _parse_dt(t["datetime"]) if t else None
    mod = _parse_dt(meta("article:modified_time", "dateModified") or ld_mod)
    canon_tag = soup.find("link", rel="canonical")
    canonical = urljoin(url, canon_tag["href"]) if canon_tag and canon_tag.get("href") else None

    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "javascript:", "#", "tel:")):
            continue
        links.append((urljoin(url, href), normalize_space(a.get_text(" ", strip=True))))

    # Full visible text before cleaning, used only to find a visible publication date near the headline
    # (many official sites put "By Office of Communications September 29, 2026" in an article header).
    full_text = normalize_space((soup.body or soup).get_text(" ", strip=True))

    for tag in soup(DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all(attrs={"class": DROP_CLASS_RE}):
        if tag.name not in ("body", "html", "main", "article"):
            tag.decompose()
    container = soup.find("article") or soup.find("main") or soup.find(attrs={"role": "main"}) or soup.body or soup
    blocks = []
    for el in container.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th", "dt", "dd", "blockquote", "pre"]):
        t = normalize_space(el.get_text(" ", strip=True))
        if t and (len(t) > 2):
            blocks.append(t)
    # de-duplicate nested repeats (li containing p etc.) while keeping order
    seen, text_blocks = set(), []
    for b in blocks:
        if b not in seen:
            seen.add(b)
            text_blocks.append(b)
    text = "\n".join(text_blocks)
    if len(text) < 200:
        text = normalize_space(container.get_text(" ", strip=True))
    if pub is None:
        # many official pages show the date only as visible text near the top
        from .facts import parse_dates
        from .util import now_utc
        pos = full_text.find(title[:60]) if title else -1
        head = full_text[pos:pos + 1500] if pos >= 0 else text[:800]
        ds = [d for d in parse_dates(head) if d <= now_utc().date()]
        if ds:
            pub = datetime(ds[0].year, ds[0].month, ds[0].day, 12, tzinfo=timezone.utc)
    return Document(url=url, title=normalize_space(title), text=text, published=pub, modified=mod,
                    canonical=canonical, links=links, description=description, site_name=site_name)
