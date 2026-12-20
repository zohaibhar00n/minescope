# Architecture

## Overview

```
 GitHub Actions runner (Ubuntu, 4 CPUs, 16 GB RAM, temporary)
 ┌──────────────────────────────────────────────────────────────────────────┐
 │ 1. read sources ──> 2. pick candidates ──> 3. fetch official page        │
 │        (config/sources.yaml)       (dedupe, relevance, recency)          │
 │ 4. extract facts (verbatim sentences + opportunity fields)               │
 │ 5. llama-server (llama.cpp, open-weight GGUF model, localhost only)      │
 │        writes the body + metadata from the fact sheet                    │
 │ 6. quality gates ──> publish (content/articles) or hold (data/holds)     │
 │ 7. maintenance: close expired listings, re-check deadlines and links     │
 │ 8. report (data/reports) ──> build site ──> commit and push              │
 └──────────────────────────────────────────────────────────────────────────┘
                 │ push to main (or staging for tests)
                 ▼
 Cloudflare Pages (Git integration) builds site/ with Astro and serves it
 minescope.pages.dev (production) · staging.minescope.pages.dev (test site)
```

The GitHub repository is the only store. Articles are Markdown files, configuration is JSON and YAML,
and run state is JSON under `data/`. Git history keeps every previous version of every file.

## Components

| Module | Role |
|---|---|
| `engine/minescope/http.py` | Polite fetcher: user agent, robots.txt, per-host delay, retries, size cap, no private addresses |
| `engine/minescope/sources.py` | Source registry; readers for RSS/Atom, Crossref and HTML listing pages; source health |
| `engine/minescope/extract.py` | HTML to clean text, title, dates, canonical URL and links |
| `engine/minescope/facts.py` | Fact sheet (verbatim sentences with metadata); scholarship and job fields |
| `engine/minescope/llm.py` | llama.cpp server backend; a mock backend for tests |
| `engine/minescope/writer.py` | Prompts per article type; front matter assembled by code, not by the model |
| `engine/minescope/quality.py` | Mandatory checks and the 0-100 score |
| `engine/minescope/store.py` | Article files, published index, seen items, hold queue, history, run lock |
| `engine/minescope/maintenance.py` | Daily maintenance of published content |
| `engine/minescope/pipeline.py` | The daily run, including the weekly research digest |
| `engine/minescope/report.py` | Daily reports and `data/status.json` |
| `site/` | Astro static site: home, sections, articles, opportunities, tags, search (Pagefind), RSS, sitemap, policies |

## Source registry

`config/sources.yaml` lists every source with: id, name, publisher, category, official URL, access method,
feed or listing URL, tier (primary or secondary), reliability (1 to 5), whether it is discovery-only,
optional keyword filter, and publication restrictions. Live health (last successful check, failures in a
row, last item count, last error) is written to `data/source_status.json` on every run. A source that fails
seven runs in a row is retried only once a week.

Secondary sources (trade news, aggregators) are discovery-only. An item from one is used only if its page
links to an official page (government, university, company, journal), which is then fetched and becomes
the main source.

## Data models

**Fact** (`facts.py`): `id`, `claim`, `evidence` (exact sentence from the stored source text),
`source_title`, `source_url`, `publisher`, `published`, `retrieved`, `kind`
(statement, figure, date, deadline, funding, eligibility), `event_date`.

**Opportunity**: organisation, programme, level, subjects, nationality rule, funding, deadline (ISO date),
all deadline dates found, the deadline's evidence sentence, time zone, application URL, documents, status
(open, upcoming, closed, unverified), eligibility sentences. Fields not stated on the official page are left
empty and shown on the site as "Not stated on the official page".

**Article front matter** (validated by `site/src/content.config.ts`): title, description, date, updated,
lastVerified, category, type, tags, author, aiAssisted, sponsored, sources (title, url, publisher, date,
retrieved), image alt text and description, opportunity, faqs, related, contentId, qualityScore,
changelog, test.

**State files**: `data/published.json` (content id to file, items and sources), `data/state/seen.json`
(every item considered and what happened to it), `data/state/linkcheck.json`, `data/state/digest.json`,
`data/history/<contentId>.jsonl` (every factual change with old and new values).

## Idempotency and concurrency

- Each article's `contentId` is a hash of the source item's normalised URL. The engine refuses to publish a
  content id that already exists, so a retried run cannot publish the same article twice.
- The daily workflow uses the concurrency group `minescope-publish`, so two runs never overlap. The engine
  also takes a lock file for the duration of a run.
- Items that could not be processed because of a network or model error are not marked as seen, so the next
  run tries them again. The look-back window widens automatically after a missed or failed run.

## Quality gates

Mandatory (any failure holds the article): reliable source, primary source fetched, citations complete,
all links answer, every figure appears in the source passages, no stray years, deadline verified (single
future deadline stated on the official page), official application page, no conflicting dates, not a
duplicate of a published article, original wording (at most 12% of 8-word sequences shared with the
source), no placeholders or chatbot text, title not misleading, no fake credentials, SEO metadata lengths,
image licence, length limits.

Scored (total 100, threshold 85): fact citation coverage (20), readability (15), added value (15), plain
style without stock phrases (10), structure (10), no keyword stuffing (10), no repeated sentences (10),
tags (5), image alt text (5).

Every attempt writes a full quality report to `data/quality/<date>/<contentId>.json`, including the facts,
the draft with citation markers and each check's result.

## Security controls

See `SECURITY.md`. In short: no secrets are needed; actions are pinned to commit SHAs; write permission
exists only in the daily job, which runs only on `main`; pull requests get read-only CI.
