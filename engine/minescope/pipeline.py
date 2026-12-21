"""The daily run: research -> facts -> draft -> checks -> publish or hold -> maintenance -> report."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .extract import Document, parse_html
from .facts import Fact, Opportunity, build_facts, extract_opportunity, opportunity_facts
from .http import Fetcher, FetchError
from .llm import Backend, LLMError
from .quality import _plain, evaluate
from .settings import Settings
from .sources import Item, Source, SourceStatus, is_official_url, load_sources, official_domains, read_source
from .store import Store
from .util import host_of, iso, normalize_space, now_utc, read_json, slugify, stable_id, today, words, write_json
from . import writer

log = logging.getLogger(__name__)


@dataclass
class Candidate:
    item: Item
    source: Source
    score: float
    kind: str


@dataclass
class Attempt:
    content_id: str
    item_id: str
    source_id: str
    title: str
    url: str
    kind: str
    decision: str            # published | held | skipped | deferred | error
    reasons: list[str] = field(default_factory=list)
    score: int | None = None
    path: str | None = None
    seconds: float = 0.0
    model_stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunResult:
    started: str
    finished: str = ""
    mode: str = "production"
    backend: str = ""
    sources_ok: int = 0
    sources_failed: int = 0
    source_errors: dict[str, str] = field(default_factory=dict)
    items_found: int = 0
    candidates: int = 0
    attempts: list[Attempt] = field(default_factory=list)
    maintenance: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    requests_made: int = 0


def relevance(text: str, kw: dict[str, list[str]]) -> float:
    t = text.lower()
    s = sum(2.0 for k in kw["strong"] if re.search(rf"\b{re.escape(k)}\b", t))
    s += sum(1.0 for k in kw["medium"] if re.search(rf"\b{re.escape(k)}\b", t))
    return s


def kind_for(src: Source) -> str:
    return {"scholarships": "scholarship", "careers": "job", "research": "research",
            "technical-guides": "guide", "mining-software": "guide"}.get(src.category, "news")


class Pipeline:
    def __init__(self, settings: Settings, fetcher: Fetcher, backend: Backend | None, *, test_mode: bool = False,
                 dry_run: bool = False, max_articles: int | None = None, time_budget_s: int = 75 * 60):
        self.s = settings
        self.f = fetcher
        self.backend = backend
        self.test_mode = test_mode
        self.dry_run = dry_run
        self.cfg = settings.engine
        self.max_articles = max_articles if max_articles is not None else self.cfg["research"]["max_articles_per_run"]
        self.store = Store(settings)
        self.status = SourceStatus(settings)
        self.sources = load_sources(settings)
        self.official = official_domains(settings, self.sources)
        self.deadline = time.monotonic() + time_budget_s
        self.result = RunResult(started=iso(now_utc()), mode="test" if test_mode else ("dry-run" if dry_run else "production"),
                                backend=backend.name if backend else "none")

    # ------------------------------------------------------------------ research
    def since(self) -> datetime:
        st = read_json(self.s.path("data", "status.json"), {})
        r = self.cfg["research"]
        now = now_utc()
        floor = now - timedelta(days=r["lookback_days_max"])
        since = now - timedelta(days=r["lookback_days_min"])
        last = st.get("last_success")
        if last:
            last_dt = datetime.fromisoformat(last.replace("Z", "+00:00")) - timedelta(days=1)
            since = min(since, last_dt)       # a missed run widens the window automatically
        return max(since, floor)

    def collect(self) -> list[Candidate]:
        since = self.since()
        kw = self.cfg["relevance_keywords"]
        cands: list[Candidate] = []
        for src in self.sources:
            if self.status.is_suspended(src):
                continue
            try:
                items = read_source(src, self.f, since)
                self.status.record(src, True, len(items))
                self.result.sources_ok += 1
            except Exception as e:  # noqa: BLE001 - one bad source must not stop the run
                self.status.record(src, False, error=str(e))
                self.result.sources_failed += 1
                self.result.source_errors[src.id] = str(e)[:200]
                continue
            self.result.items_found += len(items)
            per_src = []
            for it in items:
                st = self.store.seen_status(it.id)
                if st in ("published", "held", "skipped"):
                    continue
                if it.published and it.published < since and src.method != "html":
                    continue
                if it.published and (now_utc() - it.published).days > self.cfg["research"]["lookback_days_max"]:
                    continue
                rel = relevance(f"{it.title} {it.summary}", kw)
                if rel < self.cfg["research"]["min_relevance"] and src.category not in ("scholarships", "careers"):
                    continue
                recency = 0.0
                if it.published:
                    age = max(0.0, (now_utc() - it.published).total_seconds() / 86400)
                    recency = max(0.0, 3.0 - age / 3)
                score = rel + recency + src.reliability * 0.8 - (2 if src.discovery_only else 0)
                per_src.append(Candidate(it, src, score, kind_for(src)))
            per_src.sort(key=lambda c: -c.score)
            cands.extend(per_src[: self.cfg["research"]["max_candidates_per_source"]])
        self.status.save()
        if self.result.sources_ok == 0:
            self.result.errors.append("no source answered in this run (network problem or all sources failing)")
        cands.sort(key=lambda c: -c.score)
        self.result.candidates = len(cands)
        return cands

    # ------------------------------------------------------------------ helpers
    def fetch_doc(self, url: str) -> Document:
        page = self.f.get(url)
        if not page.ok:
            raise FetchError(f"HTTP {page.status} for {url}")
        if "html" not in page.content_type and "xml" not in page.content_type:
            raise FetchError(f"not an HTML page ({page.content_type}): {url}")
        return parse_html(page.text, page.url)

    def primary_link(self, doc: Document, discovery_host: str) -> str | None:
        best, best_score = None, 0
        for url, text in doc.links:
            h = host_of(url)
            if not h or h == discovery_host or not is_official_url(url, self.official):
                continue
            sc = 1
            if re.search(r"(apply|application|official|press release|news release|more information|further details|"
                         r"study|paper|doi|journal|vacancy|job description|read more|project page)", text, re.I):
                sc += 2
            if "doi.org" in h:
                sc += 2
            if sc > best_score:
                best, best_score = url, sc
        return best

    def existing_corpus(self) -> dict[str, str]:
        return {a.content_id: _plain(a.body) for a in self.store.all_articles() if a.content_id}

    def related_for(self, tags: list[str], category: str, exclude: str) -> list[str]:
        scored = []
        for a in self.store.all_articles():
            if a.content_id == exclude or (a.fm.get("test") and not self.test_mode):
                continue
            overlap = len(set(tags) & set(a.fm.get("tags") or []))
            sc = overlap * 2 + (1 if a.fm.get("category") == category else 0)
            if sc > 0:
                scored.append((sc, a.fm.get("date", ""), a.content_id))
        scored.sort(reverse=True)
        return [cid for _, _, cid in scored[:3]]

    # ------------------------------------------------------------------ one candidate
    def process(self, c: Candidate, existing: dict[str, str]) -> Attempt:
        t0 = time.monotonic()
        item, src = c.item, c.source
        cid = stable_id("article", item.id)
        att = Attempt(content_id=cid, item_id=item.id, source_id=src.id, title=item.title, url=item.url,
                      kind=c.kind, decision="skipped")
        if self.store.is_published(cid):
            att.reasons = ["already published (idempotency check)"]
            self.store.mark_seen(item.id, "published", "already published")
            return att
        now = now_utc()
        try:
            doc = self.fetch_doc(item.url)
        except FetchError as e:
            att.decision, att.reasons = "deferred", [f"could not fetch the item page: {e}"]
            return att

        docs: list[tuple[Document, Source | None, str]] = []   # (doc, source, publisher)
        primary_present = src.tier == "primary"
        if src.discovery_only:
            link = self.primary_link(doc, host_of(doc.url))
            if not link:
                att.reasons = ["discovery-only source and no official page linked from the item"]
                self.store.mark_seen(item.id, "skipped", att.reasons[0])
                return att
            try:
                pdoc = self.fetch_doc(link)
            except FetchError as e:
                att.decision, att.reasons = "deferred", [f"could not fetch the official page: {e}"]
                return att
            docs.append((pdoc, None, pdoc.site_name or host_of(pdoc.url)))
            docs.append((doc, src, src.publisher))
            primary_present = True
        else:
            docs.append((doc, src, src.publisher))
        main_doc, _, main_pub = docs[0]

        published = main_doc.published or item.published
        if c.kind == "news":
            if not published:
                att.reasons = ["no publication date on the source page; recency cannot be verified"]
                self.store.mark_seen(item.id, "skipped", att.reasons[0])
                return att
            if (now - published).days > self.cfg["research"]["lookback_days_max"]:
                att.reasons = [f"source published {published.date()}, too old to report as news"]
                self.store.mark_seen(item.id, "skipped", att.reasons[0])
                return att

        facts: list[Fact] = build_facts(main_doc, main_pub, now)
        opp: Opportunity | None = None
        if c.kind in ("scholarship", "job"):
            opp = extract_opportunity(main_doc, organisation=main_pub, today=now.date())
            facts += opportunity_facts(opp, main_doc, main_pub, now, start=len(facts))
            if not opp.deadline or opp.status != "open":
                att.reasons = [f"opportunity not publishable yet: deadline {opp.deadline or 'not stated'}, status {opp.status}"]
                self.store.mark_seen(item.id, "skipped", att.reasons[0], page_hash=stable_id(main_doc.text))
                return att
        if len(facts) < 4:
            att.reasons = [f"only {len(facts)} usable facts in the source; not enough for an original article"]
            self.store.mark_seen(item.id, "skipped", att.reasons[0])
            return att

        if self.backend is None:
            att.decision, att.reasons = "deferred", ["no language model available in this run"]
            return att
        if time.monotonic() > self.deadline:
            att.decision, att.reasons = "deferred", ["time budget for drafting used up; will retry next run"]
            return att

        extra = ""
        if src.restrictions:
            extra = f"SOURCE RESTRICTIONS: {src.restrictions}\n"
        try:
            draft = writer.write_draft(self.backend, c.kind, facts, main_doc.title, main_pub,
                                       max_tokens=self.cfg["model"]["max_tokens_article"],
                                       temperature=self.cfg["model"]["temperature"], extra=extra)
        except LLMError as e:
            att.decision, att.reasons = "deferred", [f"model error: {e}"]
            return att
        att.model_stats = {"seconds": round(sum(x.seconds for x in draft.completions), 1),
                           "prompt_tokens": sum(x.prompt_tokens for x in draft.completions),
                           "completion_tokens": sum(x.completion_tokens for x in draft.completions)}

        meta = draft.meta
        title = normalize_space(str(meta.get("title") or main_doc.title))[:110]
        description = writer.fit_description(str(meta.get("description") or ""))
        tags = [str(t) for t in (meta.get("tags") or [])][:6]
        faqs = []
        corpus_text = " ".join(f.evidence for f in facts)
        for fq in (meta.get("faqs") or [])[:3]:
            if isinstance(fq, dict) and fq.get("q") and fq.get("a"):
                faqs.append({"q": normalize_space(str(fq["q"]))[:200], "a": normalize_space(str(fq["a"]))[:500]})
        sources = []
        for d, _, pub in docs:
            s = {"title": d.title or pub, "url": d.url, "publisher": pub, "retrieved": iso(now)}
            if d.published:
                s["date"] = iso(d.published)
            sources.append(s)
        slug = self.store.unique_slug(slugify(title, 70), now)
        fm = writer.build_frontmatter(
            content_id=cid, title=title, description=description, category=src.category, kind=c.kind, tags=tags,
            sources=sources, published=now, opportunity=opp, faqs=faqs, image_alt=meta.get("image_alt"),
            image_description=meta.get("image_description"), quality_score=None,
            author=self.cfg["publishing"]["author"], test=self.test_mode,
            related=self.related_for([slugify(t, 30).replace("-", " ") for t in tags], src.category, cid))

        # FAQ answers are part of the article: their figures must be supported too
        body_for_checks = draft.body + "\n\n" + "\n".join(f"{x['q']} {x['a']}" for x in faqs)
        links = self.check_links([s["url"] for s in sources] + ([opp.apply_url] if opp else []))
        official_apply = is_official_url(opp.apply_url, self.official) if opp else None
        q = evaluate(content_id=cid, kind=c.kind, body=body_for_checks, fm=fm, facts=facts,
                     source_texts=[d.text for d, _, _ in docs], existing=existing,
                     source_tiers=["primary" if primary_present else src.tier], link_status=links, opportunity=opp,
                     today=now.date(), cfg={**self.cfg["quality"], "author": self.cfg["publishing"]["author"]},
                     official_apply=official_apply, primary_source_present=primary_present, source_published=published)
        fm["qualityScore"] = q.score
        body = writer.strip_markers(draft.body)
        report = q.to_dict() | {"item": {"id": item.id, "url": item.url, "source": src.id}, "facts": [f.to_dict() for f in facts],
                                "model": att.model_stats, "draft_with_markers": draft.body}
        qdir = self.s.path("data", "quality", now.date().isoformat())
        write_json(qdir / f"{cid}.json", report)
        att.score = q.score
        att.title = title
        if self.dry_run:
            att.decision = "dry-run:" + q.decision
            att.reasons = q.reasons
            out = self.s.path("data", "dryrun", now.date().isoformat())
            from .store import dump_markdown
            from .util import write_text
            write_text(out / f"{cid}.md", dump_markdown(fm, body))
        elif q.decision == "publish":
            path = self.store.publish(cid, slug, fm, body, now, [item.id], [s["url"] for s in sources])
            self.store.mark_seen(item.id, "published", "", content_id=cid)
            att.decision, att.path = "published", str(path.relative_to(self.s.root))
            existing[cid] = _plain(body)
        else:
            self.store.hold(cid, fm, body, report, now)
            self.store.mark_seen(item.id, "held", "; ".join(q.reasons)[:300], content_id=cid)
            att.decision, att.reasons = "held", q.reasons
        att.seconds = round(time.monotonic() - t0, 1)
        return att


    # ------------------------------------------------------------------ weekly research digest
    def check_links(self, urls: list[str]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for u in urls:
            if host_of(u) == "doi.org":
                try:
                    r = self.f.session.head(u, allow_redirects=False, timeout=self.f.timeout)
                    out[u] = 200 if r.status_code in (301, 302, 303, 307, 308, 200) else r.status_code
                except Exception as e:  # noqa: BLE001
                    out[u] = f"error: {type(e).__name__}"
            else:
                out[u] = self.f.check_link(u)
        return out

    def process_digest(self, cands: list[Candidate], existing: dict[str, str]) -> Attempt | None:
        papers = [c for c in cands if c.source.method == "crossref"]
        state_p = self.s.path("data", "state", "digest.json")
        st = read_json(state_p, {})
        now = now_utc()
        last = st.get("last")
        if last and (now - datetime.fromisoformat(last.replace("Z", "+00:00"))).days < 7:
            return None
        if len(papers) < 5:
            return None
        papers = papers[:12]
        week = now.strftime("%G-W%V")
        cid = stable_id("digest", week)
        att = Attempt(content_id=cid, item_id=week, source_id="crossref", title=f"Research digest {week}", url="",
                      kind="research", decision="skipped")
        if self.store.is_published(cid):
            att.reasons = ["digest for this week already published"]
            return att
        if self.backend is None:
            att.decision, att.reasons = "deferred", ["no language model available in this run"]
            return att
        facts: list[Fact] = []
        sources = []
        for i, c in enumerate(papers, 1):
            it = c.item
            n_auth = it.extra.get("n_authors", 0)
            lead = (it.extra.get("authors") or ["Unknown"])[0]
            who = lead + (" and colleagues" if n_auth > 1 else "")
            date_s = it.published.strftime("%d %B %Y") if it.published else "date not given"
            line = f'"{it.title}" by {who}, published in {it.extra.get("journal") or c.source.name} on {date_s}.'
            facts.append(Fact(id=f"F{i}", claim=line, evidence=line, source_title=it.title, source_url=it.url,
                              publisher=it.extra.get("journal") or c.source.publisher,
                              published=iso(it.published), retrieved=iso(now), kind="statement"))
            sources.append({"title": it.title, "url": it.url, "publisher": it.extra.get("journal") or c.source.publisher,
                            "retrieved": iso(now)} | ({"date": iso(it.published)} if it.published else {}))
        try:
            draft = writer.write_draft(self.backend, "research", facts, f"New mining and mineral processing research, week {week}",
                                       "Crossref metadata", max_tokens=self.cfg["model"]["max_tokens_article"],
                                       temperature=self.cfg["model"]["temperature"],
                                       extra="Describe each paper from its title only. Do not state results, methods or numbers that the title does not contain.\n")
        except LLMError as e:
            att.decision, att.reasons = "deferred", [f"model error: {e}"]
            return att
        meta = draft.meta
        # deterministic title: a model-written one tends to promise more than paper titles support
        title = f"Mining and mineral processing research roundup, {now.day} {now.strftime('%B %Y')}"
        description = writer.fit_description(
            f"{len(papers)} new papers from {', '.join(sorted({c.item.extra.get('journal') or c.source.name for c in papers})[:3])} and other journals, grouped by theme with links.")
        tags = [str(t) for t in (meta.get("tags") or ["research", "mineral processing"])][:6]
        slug = self.store.unique_slug(slugify(title, 70), now)
        fm = writer.build_frontmatter(content_id=cid, title=title, description=description, category="research",
                                      kind="research", tags=tags, sources=sources, published=now, opportunity=None, faqs=[],
                                      image_alt=meta.get("image_alt"), image_description=meta.get("image_description"),
                                      quality_score=None, author=self.cfg["publishing"]["author"], test=self.test_mode, related=[])
        links = self.check_links([s["url"] for s in sources])
        q = evaluate(content_id=cid, kind="research", body=draft.body, fm=fm, facts=facts,
                     source_texts=[f.evidence for f in facts], existing=existing, source_tiers=["primary"],
                     link_status=links, opportunity=None, today=now.date(),
                     cfg={**self.cfg["quality"], "author": self.cfg["publishing"]["author"], "max_source_ngram_overlap": 0.35},
                     official_apply=None, primary_source_present=True, source_published=None)
        fm["qualityScore"] = q.score
        body = writer.strip_markers(draft.body)
        write_json(self.s.path("data", "quality", now.date().isoformat(), f"{cid}.json"),
                   q.to_dict() | {"facts": [f.to_dict() for f in facts], "draft_with_markers": draft.body})
        att.title, att.score = title, q.score
        if self.dry_run:
            att.decision, att.reasons = "dry-run:" + q.decision, q.reasons
        elif q.decision == "publish":
            path = self.store.publish(cid, slug, fm, body, now, [c.item.id for c in papers], [s["url"] for s in sources])
            for c in papers:
                self.store.mark_seen(c.item.id, "published", "included in digest", content_id=cid)
            att.decision, att.path = "published", str(path.relative_to(self.s.root))
            from .util import write_json as wj
            wj(state_p, {"last": iso(now), "content_id": cid})
        else:
            self.store.hold(cid, fm, body, q.to_dict(), now)
            att.decision, att.reasons = "held", q.reasons
        return att

    # ------------------------------------------------------------------ run
    def run(self) -> RunResult:
        cands = self.collect()
        existing = self.existing_corpus()
        published = attempts = 0
        try:
            dig = self.process_digest(cands, existing)
            if dig:
                self.result.attempts.append(dig)
                if dig.decision == "published":
                    published += 1
        except Exception as e:  # noqa: BLE001
            log.exception("digest failed")
            self.result.errors.append(f"digest: {e!r}"[:300])
        cands = [c for c in cands if c.source.method != "crossref"]
        max_attempts = self.cfg["research"]["max_attempts_per_run"]
        for c in cands:
            if published >= self.max_articles or attempts >= max_attempts:
                break
            try:
                att = self.process(c, existing)
            except Exception as e:  # noqa: BLE001
                log.exception("candidate failed")
                att = Attempt(content_id=stable_id("article", c.item.id), item_id=c.item.id, source_id=c.source.id,
                              title=c.item.title, url=c.item.url, kind=c.kind, decision="error", reasons=[repr(e)[:300]])
                self.result.errors.append(f"{c.item.url}: {e!r}"[:300])
            self.result.attempts.append(att)
            if att.decision in ("published", "held") or att.decision.startswith("dry-run"):
                attempts += 1
            if att.decision == "published":
                published += 1
        self.store.save()
        self.result.requests_made = len(self.f.log)
        return self.result
