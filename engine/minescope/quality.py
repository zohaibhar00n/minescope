"""Editorial quality gates.

Mandatory checks block publication on failure, whatever the score. Scored checks add up to a
0-100 score; publication also needs score >= the configured threshold (85).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .facts import Fact, Opportunity, parse_dates
from .util import containment, normalize_space, numbers_in, sentences, shingles, words

AI_TELLS = [
    "delve", "tapestry", "testament", "pivotal", "game-changer", "game changer", "in today's", "ever-evolving",
    "rapidly evolving", "plays a crucial role", "plays a vital role", "plays a pivotal role", "it is important to note",
    "it's worth noting", "in conclusion", "in summary", "navigate the", "landscape of", "unlock", "embark", "elevate",
    "seamless", "cutting-edge", "state-of-the-art", "world-class", "groundbreaking", "revolutioniz", "showcas",
    "underscor", "foster", "bolster", "vibrant", "nestled", "boasts", "vital", "indispensable", "crucial",
    "paramount", "spectrum of", "a myriad", "plethora", "in the realm of",
]
CHAT_LEFTOVERS = re.compile(r"(as an ai|language model|i hope this helps|let me know|certainly!|here is the article|here's the article|"
                            r"\[insert|\[your |lorem ipsum|xx/xx|tbd\b|todo\b|as of my (last|knowledge))", re.I)
MISLEADING = re.compile(r"\b(guarantee[ds]?|shocking|you won'?t believe|secret|100% (?:free|funded|chance)|must[- ]see|"
                        r"easy money|instant(?:ly)? (?:admission|job)|no requirements|hurry|last chance|act now)\b", re.I)
FAKE_CREDENTIALS = re.compile(r"\b(our (?:team of )?(?:experts|engineers|professors|editors) (?:have|has|tested)|"
                              r"I am a (?:professor|engineer|doctor|geologist)|as a (?:professor|PhD|licensed engineer), I|"
                              r"(?:Dr|Prof|Engr)\.\s+[A-Z][a-z]+ (?:said|told MineScope))\b", re.I)
SMALL_INTS = {str(i) for i in range(0, 11)}
STOPWORDS = set("that this with from have been were their which there these those will would about into than then they them also more most such only other over under after before while where when what your some each both".split())
SPECULATION = re.compile(r"\b(suggests? that|indicates? (?:that|a)|demonstrates? that|(?:will|have|has|are|is) likely|likely to|could (?:potentially|significantly)|may help|could help|"
                         r"is expected to|paves? the way|proves? that|clearly shows?|signals? (?:a|that))\b", re.I)
HEADING_RE = re.compile(r"^#{1,6} .*$", re.M)
LIST_MARK_RE = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+", re.M)
MARKER_RE = re.compile(r"\[(F\d+(?:\s*,\s*F\d+)*)\]")


@dataclass
class Check:
    name: str
    mandatory: bool
    passed: bool
    weight: int = 0
    detail: str = ""


@dataclass
class QualityReport:
    content_id: str
    title: str
    kind: str
    checks: list[Check] = field(default_factory=list)
    score: int = 0
    decision: str = "hold"      # publish | hold
    reasons: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    def add(self, c: Check) -> None:
        self.checks.append(c)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


def _plain(body: str) -> str:
    t = MARKER_RE.sub("", body)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)  # links -> text
    t = HEADING_RE.sub("", t)
    t = LIST_MARK_RE.sub("", t)
    t = re.sub(r"[|*_`>#]", " ", t)
    return normalize_space(t)


def flesch_reading_ease(text: str) -> float:
    sents = max(1, len(sentences(text)))
    ws = words(text)
    if not ws:
        return 0.0

    def syl(w: str) -> int:
        w = w.lower()
        groups = re.findall(r"[aeiouy]+", w)
        n = len(groups) - (1 if w.endswith("e") and len(groups) > 1 else 0)
        return max(1, n)
    s = sum(syl(w) for w in ws)
    return 206.835 - 1.015 * (len(ws) / sents) - 84.6 * (s / len(ws))


def unsupported_numbers(body: str, corpus: str, allowed_extra: set[str]) -> list[str]:
    text = MARKER_RE.sub("", body)
    text = LIST_MARK_RE.sub("", text)
    allowed = set(numbers_in(corpus)) | allowed_extra
    # dates in the corpus also allow their day numbers and years
    for d in parse_dates(corpus):
        allowed.update({str(d.year), str(d.day), f"{d.day:02d}", str(d.month)})
    bad = []
    for m in re.finditer(r"(?<![A-Za-z\[])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(\s*%|\s*percent)?", text):
        raw = m.group(1).replace(",", "")
        n = raw.rstrip("0").rstrip(".") if "." in raw else raw
        if n in allowed:
            continue
        # small counting numbers without a unit are allowed ("two sections", "Step 3")
        if n in SMALL_INTS and not m.group(2):
            continue
        bad.append(m.group(0).strip())
    return sorted(set(bad))


def evaluate(*, content_id: str, kind: str, body: str, fm: dict[str, Any], facts: list[Fact],
             source_texts: list[str], existing: dict[str, str], source_tiers: list[str],
             link_status: dict[str, Any], opportunity: Opportunity | None, today: date,
             cfg: dict[str, Any], official_apply: bool | None, primary_source_present: bool,
             source_published: datetime | None) -> QualityReport:
    q = QualityReport(content_id=content_id, title=fm.get("title", ""), kind=kind)
    plain = _plain(body)
    n_words = len(words(plain))
    corpus = normalize_space(" ".join([f.evidence for f in facts] + [f.source_title for f in facts]))
    q.stats.update({"words": n_words, "facts": len(facts)})

    # ---------------- mandatory checks ----------------
    q.add(Check("reliable_sources", True, bool(source_tiers) and any(t == "primary" for t in source_tiers),
                detail=f"tiers={source_tiers}"))
    q.add(Check("primary_source_verified", True, primary_source_present,
                detail="article rests on a fetched primary/official page" if primary_source_present else "no primary source page was fetched"))
    sources = fm.get("sources") or []
    complete = len(sources) >= cfg["min_sources"] and all(s.get("url", "").startswith("https://") and s.get("title") for s in sources)
    q.add(Check("citation_completeness", True, complete, detail=f"{len(sources)} sources"))

    broken = {u: s for u, s in link_status.items() if not (isinstance(s, int) and s < 400)}
    q.add(Check("links_working", True, not broken, detail="all links answered" if not broken else f"broken: {broken}"))

    bad_numbers = unsupported_numbers(body, corpus, {str(today.year)})
    q.add(Check("no_unsupported_figures", True, not bad_numbers,
                detail="every figure appears in the source passages" if not bad_numbers else f"not in sources: {bad_numbers[:12]}"))

    # years mentioned must exist in the sources (catches invented history)
    years_body = {y for y in re.findall(r"\b(19\d{2}|20\d{2})\b", plain)}
    years_src = set(re.findall(r"\b(19\d{2}|20\d{2})\b", corpus)) | {str(today.year)}
    stray_years = sorted(years_body - years_src)
    dates_ok = not stray_years
    if source_published and source_published.date() > today + timedelta(days=1):
        dates_ok = False
    q.add(Check("dates_valid", True, dates_ok, detail=f"stray years {stray_years}" if stray_years else "dates consistent"))

    if kind in ("scholarship", "job"):
        o = opportunity
        ok = bool(o and o.deadline and o.status == "open" and o.deadline_evidence)
        detail = "no deadline on official page" if not (o and o.deadline) else f"deadline {o.deadline} ({o.status})"
        if o and len([d for d in o.deadline_candidates if d >= today.isoformat()]) > 1:
            ok, detail = False, f"conflicting future deadlines {o.deadline_candidates}"
        if not cfg.get("opportunity_requires_deadline", True) and o and not o.deadline:
            ok = True
        q.add(Check("deadline_verified", True, ok, detail=detail))
        q.add(Check("official_application_page", True, bool(official_apply),
                    detail=(o.apply_url if o else "none")))
        if o:
            body_dates = {d.isoformat() for d in parse_dates(plain)}
            corpus_dates = {d.isoformat() for d in parse_dates(corpus)}
            stray = sorted(body_dates - corpus_dates)
            q.add(Check("no_conflicting_dates", True, not stray, detail=f"dates not in sources: {stray}" if stray else "all dates from sources"))

    # duplicates against published articles
    mine = shingles(plain, 5)
    worst_id, worst = None, 0.0
    for cid, text in existing.items():
        if cid == content_id:
            continue
        other = shingles(text, 5)
        sim = len(mine & other) / max(1, len(mine | other))
        if sim > worst:
            worst_id, worst = cid, sim
    q.add(Check("not_duplicate", True, worst <= cfg["max_similarity_existing"],
                detail=f"max similarity {worst:.2f} with {worst_id}"))
    q.stats["max_similarity_existing"] = round(worst, 3)

    # originality vs the source text (spinning / copying)
    src_sh = set()
    for t in source_texts:
        src_sh |= shingles(t, 8)
    overlap = containment(shingles(plain, 8), src_sh)
    q.stats["source_8gram_overlap"] = round(overlap, 3)
    q.add(Check("original_wording", True, overlap <= cfg["max_source_ngram_overlap"],
                detail=f"{overlap:.0%} of 8-word sequences match the source"))

    leftovers = CHAT_LEFTOVERS.findall(body + " " + fm.get("title", "") + " " + fm.get("description", ""))
    q.add(Check("no_placeholders_or_chat_text", True, not leftovers, detail=str(leftovers[:5])))
    misleading = MISLEADING.findall(fm.get("title", "") + " " + fm.get("description", ""))
    q.add(Check("title_not_misleading", True, not misleading, detail=str(misleading)))
    creds = FAKE_CREDENTIALS.findall(body)
    q.add(Check("no_fake_credentials", True, not creds and fm.get("author") == cfg.get("author", "MineScope Desk"),
                detail=str(creds[:3])))
    tl = len(fm.get("title", ""))
    dl = len(fm.get("description", ""))
    seo_ok = cfg["title_length"][0] <= tl <= cfg["title_length"][1] and cfg["description_length"][0] <= dl <= cfg["description_length"][1]
    q.add(Check("seo_metadata", True, seo_ok, detail=f"title {tl} chars, description {dl} chars"))
    img = fm.get("image")
    q.add(Check("image_licence", True, (not img) or (not img.get("src")) or bool(img.get("licence")),
                detail="no image file used" if not (img and img.get("src")) else "image licence recorded"))
    min_w = cfg["min_words"].get(kind, 400)
    q.add(Check("length", True, min_w <= n_words <= cfg["max_words"], detail=f"{n_words} words (min {min_w})"))

    # ---------------- scored checks (total 100) ----------------
    # Figure attribution: every sentence with figures must either cite a valid fact marker, or have all
    # of its figures inside one single fact (so figures are not mixed up between facts).
    markers = MARKER_RE.findall(body)
    fact_ids = {f.id for f in facts}
    used = {x.strip() for m in markers for x in m.split(",")}
    invalid_markers = sorted(used - fact_ids)
    fact_nums = [set(numbers_in(f.evidence)) for f in facts]
    marked = MARKER_RE.sub(lambda m: f" <<{m.group(1)}>>", body)
    num_sents, attributed = 0, 0
    for sent in sentences(LIST_MARK_RE.sub("", HEADING_RE.sub("", marked))):
        nums = {n for n in numbers_in(re.sub(r"<<[^>]+>>", "", sent)) if n not in SMALL_INTS}
        if not nums:
            continue
        num_sents += 1
        if "<<" in sent or any(nums <= fn for fn in fact_nums):
            attributed += 1
    coverage = attributed / num_sents if num_sents else 1.0
    q.stats["figure_attribution"] = round(coverage, 2)
    q.add(Check("figure_attribution", False, coverage >= 0.85 and not invalid_markers, 20,
                f"{coverage:.0%} of sentences with figures trace to a single fact or cite one; invalid markers {invalid_markers}"))

    fre = flesch_reading_ease(plain)
    sl = [len(words(s)) for s in sentences(plain)] or [0]
    avg_sl = sum(sl) / len(sl)
    q.stats.update({"flesch": round(fre, 1), "avg_sentence_words": round(avg_sl, 1)})
    # paper titles in a research digest are jargon by nature, so only sentence length is checked there
    q.add(Check("readability", False, (kind == "research" or 20 <= fre) and avg_sl <= 26, 15, f"Flesch {fre:.0f}, {avg_sl:.0f} words per sentence"))

    tells = [t for t in AI_TELLS if t in plain.lower()]
    corpus_l = corpus.lower()
    spec = [m.group(0) for m in SPECULATION.finditer(plain) if m.group(0).lower() not in corpus_l]
    q.stats["speculative_phrases"] = spec[:8]
    q.add(Check("plain_style", False, len(tells) <= 1 and len(spec) <= 2, 10, f"stock phrases: {tells}; speculation: {spec[:5]}"))

    h2 = len(re.findall(r"^## ", body, re.M))
    q.add(Check("structure", False, h2 >= 3, 10, f"{h2} sections"))

    content_words = [w for w in words(re.sub(r"\\[a-z]+", " ", plain)) if len(w) > 3 and w not in STOPWORDS]
    top = Counter(content_words).most_common(1)
    density = (top[0][1] / max(1, len(content_words))) if top else 0
    q.add(Check("no_keyword_stuffing", False, density <= 0.05, 10, f"top word {top[0] if top else None} at {density:.1%}"))

    reps = [s for s, c in Counter(sentences(plain)).items() if c > 1]
    q.add(Check("no_repetition", False, not reps, 10, f"{len(reps)} repeated sentences"))

    tags = fm.get("tags") or []
    q.add(Check("tags", False, 2 <= len(tags) <= 6, 5, f"{len(tags)} tags"))
    q.add(Check("image_alt_text", False, bool(img and img.get("alt")), 5, "alt text present" if img and img.get("alt") else "missing"))

    added_value = h2 >= 3 and (len(facts) >= 4) and overlap <= cfg["max_source_ngram_overlap"] / 2
    q.add(Check("added_value", False, added_value, 15, "structured explanation from several facts with original wording"))

    q.score = sum(c.weight for c in q.checks if not c.mandatory and c.passed)
    failed_mandatory = [c for c in q.checks if c.mandatory and not c.passed]
    q.reasons = [f"{c.name}: {c.detail}" for c in failed_mandatory]
    if q.score < cfg["publish_threshold"]:
        q.reasons.append(f"score {q.score} below {cfg['publish_threshold']}")
    q.decision = "publish" if not q.reasons else "hold"
    return q
