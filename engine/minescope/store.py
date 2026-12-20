"""Repository-backed storage: articles, the published index, seen items, the hold queue and history."""
from __future__ import annotations

import os
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from .settings import Settings
from .util import iso, normalize_space, now_utc, read_json, write_json, write_text

FM_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_Dumper.add_representer(str, _str_presenter)


class _Loader(yaml.SafeLoader):
    """SafeLoader that keeps dates as strings, so a load/save cycle never changes their format."""


_Loader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag != "tag:yaml.org,2002:timestamp"]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def dump_markdown(fm: dict[str, Any], body: str) -> str:
    y = yaml.dump(fm, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000)
    return f"---\n{y}---\n\n{body.strip()}\n"


def load_markdown(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    m = FM_RE.match(text)
    if not m:
        return {}, text
    return yaml.load(m.group(1), Loader=_Loader) or {}, m.group(2)


@dataclass
class ArticleFile:
    path: Path
    fm: dict[str, Any]
    body: str

    @property
    def content_id(self) -> str:
        return str(self.fm.get("contentId", ""))


class Store:
    def __init__(self, settings: Settings):
        self.s = settings
        self.articles_dir = settings.path(settings.engine["publishing"]["articles_dir"])
        self.holds_dir = settings.path(settings.engine["publishing"]["holds_dir"])
        self.state_dir = settings.path("data", "state")
        self.index_path = settings.path("data", "published.json")
        self.seen_path = self.state_dir / "seen.json"
        self.index: dict[str, dict] = read_json(self.index_path, {})
        self.seen: dict[str, dict] = read_json(self.seen_path, {})

    # -- articles ---------------------------------------------------------------------
    def all_articles(self) -> list[ArticleFile]:
        out = []
        for p in sorted(self.articles_dir.rglob("*.md")):
            fm, body = load_markdown(p)
            out.append(ArticleFile(p, fm, body))
        return out

    def article_path(self, slug: str, when: datetime) -> Path:
        return self.articles_dir / str(when.year) / f"{slug}.md"

    def unique_slug(self, slug: str, when: datetime) -> str:
        cand, n = slug, 2
        while self.article_path(cand, when).exists() or any(
                v.get("slug") == cand for v in self.index.values()):
            cand = f"{slug}-{n}"
            n += 1
        return cand

    def is_published(self, content_id: str) -> bool:
        if content_id in self.index:
            return True
        return any(a.content_id == content_id for a in self.all_articles())

    def publish(self, content_id: str, slug: str, fm: dict[str, Any], body: str, when: datetime,
                item_ids: list[str], source_urls: list[str]) -> Path:
        if self.is_published(content_id):
            raise FileExistsError(f"{content_id} already published")
        path = self.article_path(slug, when)
        write_text(path, dump_markdown(fm, body))
        self.index[content_id] = {"slug": slug, "path": str(path.relative_to(self.s.root)), "title": fm["title"],
                                  "published": iso(when), "items": item_ids, "sources": source_urls,
                                  "category": fm["category"], "type": fm["type"], "test": bool(fm.get("test"))}
        write_json(self.index_path, self.index)
        return path

    def save_article(self, a: ArticleFile) -> None:
        write_text(a.path, dump_markdown(a.fm, a.body))

    # -- holds ------------------------------------------------------------------------
    def hold(self, content_id: str, fm: dict[str, Any], body: str, report: dict[str, Any], when: datetime) -> Path:
        d = self.holds_dir / when.date().isoformat()
        write_text(d / f"{content_id}.md", dump_markdown(fm, body))
        write_json(d / f"{content_id}.quality.json", report)
        return d / f"{content_id}.md"

    # -- seen items -------------------------------------------------------------------
    def mark_seen(self, item_id: str, status: str, reason: str = "", **extra: Any) -> None:
        rec = self.seen.get(item_id, {"first_seen": iso(now_utc())})
        rec.update({"status": status, "updated": iso(now_utc()), "reason": reason[:300], **extra})
        self.seen[item_id] = rec

    def seen_status(self, item_id: str) -> str | None:
        r = self.seen.get(item_id)
        return r.get("status") if r else None

    def prune_seen(self, days: int = 400) -> None:
        cutoff = now_utc() - timedelta(days=days)
        for k in list(self.seen):
            ts = self.seen[k].get("updated") or self.seen[k].get("first_seen")
            try:
                if ts and datetime.fromisoformat(ts.replace("Z", "+00:00")) < cutoff:
                    del self.seen[k]
            except ValueError:
                pass

    def save(self) -> None:
        self.prune_seen()
        write_json(self.seen_path, self.seen)
        write_json(self.index_path, self.index)

    # -- history ----------------------------------------------------------------------
    def record_history(self, content_id: str, field: str, old: Any, new: Any, reason: str) -> None:
        p = self.s.path("data", "history", f"{content_id}.jsonl")
        p.parent.mkdir(parents=True, exist_ok=True)
        import json
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": iso(now_utc()), "field": field, "old": old, "new": new, "reason": reason},
                               ensure_ascii=False, default=str) + "\n")


class RunLock:
    """Prevents two runs from publishing at once (backs up the workflow's concurrency group)."""

    def __init__(self, settings: Settings, run_id: str, max_age_hours: int = 3):
        self.path = settings.path("data", "state", "run.lock")
        self.run_id = run_id
        self.max_age = timedelta(hours=max_age_hours)

    def __enter__(self):
        existing = read_json(self.path, None)
        if existing:
            started = datetime.fromisoformat(existing["started"].replace("Z", "+00:00"))
            if now_utc() - started < self.max_age and existing.get("run_id") != self.run_id:
                raise RuntimeError(f"another run holds the lock: {existing}")
        write_json(self.path, {"run_id": self.run_id, "started": iso(now_utc()), "host": socket.gethostname(), "pid": os.getpid()})
        return self

    def __exit__(self, *exc):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        return False
