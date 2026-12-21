"""Builds prompts, calls the model and assembles the Markdown article with deterministic front matter."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .facts import Fact, Opportunity
from .llm import Backend, Completion
from .util import iso, normalize_space, slugify

SYSTEM = """You are a careful technical writer for MineScope, an English-language publication for mining engineers, mineral processing engineers, geologists and students.

Rules you must follow:
1. Use ONLY the numbered facts you are given. Do not add any number, date, name, place, amount, deadline, ranking, salary or requirement that is not in the facts.
2. After every sentence that uses a fact, put its fact number in square brackets, like [F3]. Sentences that only explain general background need no number, and must contain no figures.
3. Report company and government statements as their statements ("the company said", "according to the USGS").
4. Write plain, specific English. Keep most sentences under 22 words. Never use these words or phrases: vital, crucial, pivotal, essential role, indispensable, paramount, delve, testament, game-changer, landscape, spectrum, in today's world, it is important to note, additionally, furthermore.
5. Do not copy long phrases from the facts. Explain them in your own words, keeping figures exactly as given.
6. Do not write a title, a source list or a byline. Start with the opening paragraph.
7. Use Markdown: ## for section headings, tables only for real data, no bold except table headers.
8. If the facts are not enough to fill a section, keep the section short rather than inventing material.
9. Do not speculate. Do not say what a finding "suggests", "indicates", "demonstrates" or "will likely" lead to unless a fact says so. Background may explain general engineering ideas, but must not describe this specific case beyond the facts.
10. Do not calculate new numbers. Use the figures exactly as the facts give them."""

TEMPLATES: dict[str, dict[str, Any]] = {
    "news": {"sections": ["What happened", "Background", "Why it matters for the industry", "Technical and economic points", "What to watch next"],
             "guide": "Explain what happened and when, why it matters, the technical significance, and the economic implications, using only the facts."},
    "research": {"sections": ["Themes in this batch", "The papers", "Where to read them"],
                 "guide": "This is a digest of newly published papers. Group the papers by theme, then give each paper one or two sentences that explain, in plain words, what its title says it studies and why that topic matters to mining or mineral processing engineers in general. Never describe results, methods or conclusions that the title does not state. Keep 'Where to read them' to two sentences saying the links are in the source list and some papers may be behind a paywall."},
    "scholarship": {"sections": ["About the opportunity", "Who can apply", "Funding", "Deadline and how to apply", "Documents to prepare", "Things to check before applying"],
                    "guide": "Explain the opportunity for a mining or mineral engineering student. Use the official facts for eligibility, funding and the deadline. If a detail is not in the facts, say that the official page does not state it."},
    "job": {"sections": ["About the role", "Who can apply", "Deadline and how to apply", "Skills that help"],
            "guide": "Explain the vacancy or graduate programme. Use only the official facts for requirements and deadlines. The skills section may give general advice without figures."},
    "guide": {"sections": ["The idea in brief", "Key terms", "How it works", "Worked example", "Common mistakes", "Further reading"],
              "guide": "Teach the topic clearly to a final-year student. Equations and the worked example must use only the formulas and values in the facts."},
    "career": {"sections": ["What the role involves", "Entry requirements", "Skills to build", "Where to look for openings"],
               "guide": "Give practical career guidance using only the facts for any requirement or figure."},
    "explainer": {"sections": ["The short version", "Background", "The details", "What it means"],
                  "guide": "Explain the subject clearly using only the facts."},
}

META_PROMPT = """Return JSON only, with these keys:
"title": a factual headline of 45 to 90 characters. No clickbait, no question marks, no words like "guaranteed", "shocking" or "must". Do not call something new unless the facts show it was announced recently.
"description": one sentence of 100 to 155 characters summarising the article for search results.
"tags": 3 to 6 short lowercase topic tags.
"faqs": 0 to 3 objects {{"q": ..., "a": ...}} answering questions a student would ask, using only the facts. Use [] if the facts do not support useful answers.
"image_alt": alt text (under 120 characters) for a simple editorial illustration of the topic.
"image_description": one sentence describing that illustration.

SOURCE TITLE: {source_title}
ARTICLE TYPE: {kind}

Facts:
{facts}

Article draft:
{draft}
"""


def facts_block(facts: list[Fact]) -> str:
    return "\n".join(f"[{f.id}] {f.evidence}" for f in facts)


def article_prompt(kind: str, facts: list[Fact], source_title: str, publisher: str, extra: str = "") -> str:
    t = TEMPLATES.get(kind, TEMPLATES["explainer"])
    sections = "\n".join(f"## {s}" for s in t["sections"])
    return f"""Write a MineScope article of 550 to 900 words.

ARTICLE TYPE: {kind}
SOURCE TITLE: {source_title}
PUBLISHER: {publisher}
{extra}
Task: {t['guide']}

Use these section headings, in this order, after an opening paragraph of 2 to 3 sentences:
{sections}

Facts (the only information you may use):
{facts_block(facts)}
"""


@dataclass
class Draft:
    body: str
    meta: dict[str, Any]
    completions: list[Completion] = field(default_factory=list)


MARKER_RE = re.compile(r"\s?\[(F\d+(?:\s*,\s*F\d+)*)\]")


def strip_markers(body: str) -> str:
    return MARKER_RE.sub("", body)


def clean_body(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", text)
    lines = text.splitlines()
    while lines and (lines[0].startswith("# ") or not lines[0].strip()):
        lines.pop(0)                                       # the model sometimes adds a title anyway
    text = "\n".join(lines)
    text = re.sub(r"\n#{1}\s", "\n## ", text)
    # drop any trailing "Sources"/"References" section the model adds; we render sources ourselves
    text = re.split(r"\n##\s*(Sources|References|Source list)\b", text, flags=re.I)[0]
    return text.strip() + "\n"


def fit_description(text: str, limit: int = 160) -> str:
    """Shortens a model-written description at a word boundary so it fits search-result length."""
    text = normalize_space(text)
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    for sep in (". ", "; ", ", "):
        i = cut.rfind(sep)
        if i >= 80:
            return cut[:i].rstrip(",;") + "."
    return cut.rsplit(" ", 1)[0].rstrip(",;:") + "."


def parse_meta(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def write_draft(backend: Backend, kind: str, facts: list[Fact], source_title: str, publisher: str,
                *, max_tokens: int, temperature: float, extra: str = "") -> Draft:
    c1 = backend.chat(SYSTEM, article_prompt(kind, facts, source_title, publisher, extra),
                      max_tokens=max_tokens, temperature=temperature)
    body = clean_body(c1.text)
    c2 = backend.chat("You write precise metadata for a technical publication. Output valid JSON only.",
                      META_PROMPT.format(source_title=source_title, kind=kind, facts=facts_block(facts),
                                         draft=strip_markers(body)[:3500]),
                      max_tokens=500, temperature=0.2, json_mode=True)
    return Draft(body=body, meta=parse_meta(c2.text), completions=[c1, c2])


def build_frontmatter(*, content_id: str, title: str, description: str, category: str, kind: str,
                      tags: list[str], sources: list[dict], published: datetime, opportunity: Opportunity | None,
                      faqs: list[dict], image_alt: str | None, image_description: str | None,
                      quality_score: int | None, author: str, test: bool, related: list[str]) -> dict[str, Any]:
    fm: dict[str, Any] = {
        "title": normalize_space(title),
        "description": normalize_space(description),
        "date": iso(published),
        "lastVerified": iso(published),
        "category": category,
        "type": kind,
        "tags": sorted({slugify(t, 30).replace("-", " ") for t in tags if t})[:6],
        "author": author,
        "aiAssisted": True,
        "sources": sources,
        "contentId": content_id,
    }
    if image_alt:
        fm["image"] = {"alt": normalize_space(image_alt)[:120], "description": normalize_space(image_description or "")[:200]}
    if opportunity:
        o = {
            "kind": {"job": "job", "scholarship": "scholarship"}.get(kind, "scholarship"),
            "status": opportunity.status,
            "organisation": opportunity.organisation,
            "applyUrl": opportunity.apply_url,
            "lastChecked": iso(published),
            "subjects": opportunity.subjects,
            "documents": opportunity.documents,
            "deadline": opportunity.deadline or "unknown",
        }
        if opportunity.level and opportunity.level in ("Graduate programme",):
            o["kind"] = "graduate-programme"
        if opportunity.level == "Internship":
            o["kind"] = "internship"
        for k_src, k_dst in (("programme", "programme"), ("level", "level"), ("nationality", "nationality"),
                             ("funding", "funding"), ("deadline_timezone", "deadlineTimezone")):
            v = getattr(opportunity, k_src)
            if v:
                o[k_dst] = v[:300] if isinstance(v, str) else v
        fm["opportunity"] = o
    if faqs:
        fm["faqs"] = faqs
    if related:
        fm["related"] = related
    if quality_score is not None:
        fm["qualityScore"] = quality_score
    if test:
        fm["test"] = True
    return fm
