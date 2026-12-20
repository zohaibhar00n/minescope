"""Structured fact extraction. Every fact keeps the exact supporting passage from the source text.

The engine never asks the language model what is true. Facts are sentences taken verbatim from the
stored source text; the model only writes prose around them, and the checks compare its output to them.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from dateutil import parser as dateparser

from .extract import Document
from .util import iso, normalize_space, numbers_in, sentences

MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE_PATTERNS = [
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({MONTHS})\.?,?\s+(\d{{4}})\b", re.I),  # 15 January 2027
    re.compile(rf"\b({MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I),            # January 15, 2027
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),                                                       # 2027-01-15
]
DEADLINE_TRIGGER = re.compile(
    r"(deadline|closing date|closes on|close on|applications? (?:must be|should be)? ?(?:received|submitted)|apply by|"
    r"applications? close|application period (?:ends|closes)|submission deadline|due (?:by|on)|until)", re.I)
TZ_RE = re.compile(r"\b(?:(GMT|UTC)\s?[+-]\s?\d{1,2}(?::?\d{2})?|GMT|UTC|BST|CET|CEST|EET|AEST|AEDT|AWST|ACST|EST|EDT|CST|CDT|MST|MDT|PST|PDT|PKT|JST|KST|SAST|NZDT|NZST|IST)\b")
FUNDING_RE = re.compile(r"(fully[- ]funded|stipend|tuition|fees? (?:are )?(?:covered|waived|paid)|scholarship (?:covers|includes|provides)|"
                        r"allowance|salary|per (?:year|annum|month)|living costs|travel costs|health insurance|maintenance grant)", re.I)
ELIGIBILITY_RE = re.compile(r"(eligib|applicants? (?:must|should|need)|open to|nationals?|citizens?|international (?:students|applicants)|"
                            r"home (?:students|fee)|bachelor'?s degree|master'?s degree|first[- ]class|upper second|2:1|GPA|CGPA|IELTS|TOEFL|"
                            r"work experience|years? of experience)", re.I)
DOCS_RE = re.compile(r"(\bCV\b|curriculum vitae|resume|transcripts?|letters? of recommendation|references?|referees?|"
                     r"personal statement|statement of purpose|motivation letter|cover letter|research proposal|passport|"
                     r"IELTS|TOEFL|degree certificate|writing sample)", re.I)
LEVEL_RE = [("PhD", re.compile(r"\b(PhD|Ph\.D|doctoral|doctorate|DPhil|studentship)\b", re.I)),
            ("Master's", re.compile(r"\b(master'?s|MSc|M\.Sc|MEng|MPhil|MS degree|postgraduate taught)\b", re.I)),
            ("Postdoctoral", re.compile(r"\b(postdoc|post-doctoral|postdoctoral|research fellow)\b", re.I)),
            ("Graduate programme", re.compile(r"\b(graduate programme|graduate program|graduate trainee|trainee engineer)\b", re.I)),
            ("Internship", re.compile(r"\b(internship|intern|vacation (?:work|student)|summer student)\b", re.I))]
RELEVANT_RE = re.compile(r"(mining|mine|mineral|ore|metal|lithium|copper|nickel|cobalt|graphite|rare earth|gold|deposit|"
                         r"processing|refin|smelt|flotation|leach|tonnes?|tons?|production|reserve|resource|percent|%|"
                         r"million|billion|investment|capacity|exploration|critical|supply|demand|battery)", re.I)
UNIT_RE = re.compile(r"(%|percent|tonnes?|tons?|\bt\b|kt|Mt|Mtpa|ktpa|kg|g/t|ppm|km|metres?|meters?|\bm\b|US\$|\$|USD|EUR|€|£|GBP|PKR|Rs\.?|"
                     r"million|billion|MW|GW|GWh|MWh|years?|months?|days?)", re.I)


@dataclass
class Fact:
    id: str
    claim: str
    evidence: str            # exact passage from the source text
    source_title: str
    source_url: str
    publisher: str
    published: str | None
    retrieved: str
    kind: str = "statement"  # statement | figure | date | deadline | funding | eligibility | document | level
    event_date: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Opportunity:
    organisation: str
    programme: str | None
    level: str | None
    subjects: list[str]
    nationality: str | None
    funding: str | None
    deadline: str | None             # ISO date, or None if not found
    deadline_candidates: list[str]
    deadline_evidence: str | None
    deadline_timezone: str | None
    apply_url: str
    documents: list[str]
    status: str
    eligibility: list[str] = field(default_factory=list)


def parse_dates(text: str) -> list[date]:
    out = []
    for pat in DATE_PATTERNS:
        for m in pat.finditer(text):
            try:
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", m.group(0)):
                    d = date.fromisoformat(m.group(0))
                else:
                    d = dateparser.parse(m.group(0), fuzzy=False, dayfirst=True).date()
            except (ValueError, OverflowError):
                continue
            if 1990 <= d.year <= 2100:
                out.append(d)
    return out


def score_sentence(s: str) -> float:
    score = 0.0
    if numbers_in(s):
        score += 1.5
    if UNIT_RE.search(s):
        score += 1.0
    score += min(3, len(RELEVANT_RE.findall(s))) * 0.7
    if parse_dates(s):
        score += 0.8
    n = len(s.split())
    if n < 6 or n > 70:
        score -= 2
    if re.search(r"(cookie|subscribe|click here|sign up|javascript|share this|all rights reserved|privacy policy)", s, re.I):
        score -= 5
    return score


def build_facts(doc: Document, publisher: str, retrieved: datetime, limit: int = 24) -> list[Fact]:
    sents = []
    for block in doc.text.split("\n"):
        sents.extend(sentences(block))
    ranked = sorted(((score_sentence(s), i, s) for i, s in enumerate(sents)), key=lambda x: (-x[0], x[1]))
    chosen = sorted([x for x in ranked if x[0] >= 1.5][:limit], key=lambda x: x[1])  # keep document order
    facts = []
    for n, (_, _, s) in enumerate(chosen, 1):
        kind = "figure" if numbers_in(s) and UNIT_RE.search(s) else ("date" if parse_dates(s) else "statement")
        ds = parse_dates(s)
        facts.append(Fact(id=f"F{n}", claim=s, evidence=s, source_title=doc.title, source_url=doc.url,
                          publisher=publisher, published=iso(doc.published), retrieved=iso(retrieved), kind=kind,
                          event_date=ds[0].isoformat() if ds else None))
    return facts


def extract_opportunity(doc: Document, organisation: str, today: date, apply_url: str | None = None) -> Opportunity:
    sents = []
    for block in doc.text.split("\n"):
        sents.extend(sentences(block))
    deadline_hits: list[tuple[date, str]] = []
    for s in sents:
        if DEADLINE_TRIGGER.search(s):
            for d in parse_dates(s):
                deadline_hits.append((d, s))
    distinct = sorted({d for d, _ in deadline_hits})
    future = [d for d in distinct if d >= today]
    deadline = deadline_ev = tz = None
    if len(future) == 1:
        deadline = future[0]
        deadline_ev = next(s for d, s in deadline_hits if d == deadline)
    elif not future and distinct:
        deadline = distinct[-1]       # latest past deadline -> closed
        deadline_ev = next(s for d, s in deadline_hits if d == deadline)
    if deadline_ev:
        m = TZ_RE.search(deadline_ev)
        tz = m.group(0) if m else None

    title_norm = normalize_space(doc.title).lower()
    body_sents = [s for s in sents if len(s.split()) >= 7 and normalize_space(s).lower() != title_norm]
    funding = sorted((s for s in body_sents if FUNDING_RE.search(s)),
                     key=lambda s: -len(re.findall(r"(stipend|tuition|fees|covers|per (?:year|annum|month)|salary|allowance)", s, re.I)))[:4]
    elig = [s for s in body_sents if ELIGIBILITY_RE.search(s)][:6]
    nat_candidates = [s for s in body_sents if re.search(r"(open to|eligible|nationals?|citizens?|applicants from|candidates from|residents?)", s, re.I)
                      and not re.search(r"(fee|rate|tuition|stipend)", s, re.I)]
    nationality = nat_candidates[0] if nat_candidates else None
    docs = []
    for s in sents:
        for m in DOCS_RE.finditer(s):
            name = m.group(0).strip()
            key = name.lower()
            if key not in [d.lower() for d in docs]:
                docs.append(name)
    blob = doc.title + " " + doc.text[:4000]
    level = next((name for name, rx in LEVEL_RE if rx.search(blob)), None)
    if not apply_url:
        apply_url = doc.url
        for url, text in doc.links:
            if re.search(r"\b(apply|application|how to apply|apply now|apply online)\b", text, re.I):
                apply_url = url
                break
    if deadline is None:
        status = "unverified"
    elif deadline < today:
        status = "closed"
    else:
        status = "open"
    subjects = sorted({m.group(0).lower() for m in re.finditer(
        r"(mining engineering|mineral processing|metallurgy|extractive metallurgy|geology|geological engineering|geotechnical engineering|"
        r"rock mechanics|lithium|critical minerals?|rare earth elements?|hydrometallurgy|mineral economics|geoscience|materials science)",
        blob, re.I)})
    return Opportunity(
        organisation=organisation, programme=doc.title or None, level=level, subjects=[s.title() for s in subjects][:6],
        nationality=normalize_space(nationality) if nationality else None,
        funding=normalize_space(" ".join(funding[:2])) if funding else None,
        deadline=deadline.isoformat() if deadline else None,
        deadline_candidates=[d.isoformat() for d in distinct], deadline_evidence=deadline_ev,
        deadline_timezone=tz, apply_url=apply_url, documents=docs[:10], status=status, eligibility=elig)


def opportunity_facts(opp: Opportunity, doc: Document, publisher: str, retrieved: datetime, start: int) -> list[Fact]:
    out = []
    n = start

    def add(kind: str, evidence: str | None):
        nonlocal n
        if not evidence:
            return
        n += 1
        ds = parse_dates(evidence)
        out.append(Fact(id=f"F{n}", claim=evidence, evidence=evidence, source_title=doc.title, source_url=doc.url,
                        publisher=publisher, published=iso(doc.published), retrieved=iso(retrieved), kind=kind,
                        event_date=ds[0].isoformat() if ds else None))

    add("deadline", opp.deadline_evidence)
    if opp.funding:
        for s in sentences(opp.funding):
            add("funding", s)
    for s in opp.eligibility[:4]:
        add("eligibility", s)
    return out


def evidence_corpus(facts: list[Fact], extra: list[str] | None = None) -> str:
    parts = [f.evidence for f in facts] + [f.source_title for f in facts] + list(extra or [])
    return normalize_space(" \n ".join(parts))
