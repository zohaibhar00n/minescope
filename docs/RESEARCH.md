# Phase 1 research notes (December 2026)

## Hosting and automation

- GitHub-hosted Linux runners for public repositories have 4 CPUs, 16 GB RAM and 14 GB SSD, and Actions
  usage on standard runners is free in public repositories.
  Sources: GitHub Docs, "GitHub-hosted runners reference" and "Usage limits, billing, and administration".
- Each job may run up to 6 hours; a workflow run up to 35 days. Source: GitHub Docs, "Actions limits".
- Scheduled workflows run only on the default branch, can be delayed under high load, may have queued jobs
  dropped under very high load, run at most every 5 minutes, and in public repositories are disabled after
  60 days without repository activity. Source: GitHub Docs, "Events that trigger workflows" and
  "Disabling and enabling a workflow".
- Cloudflare Pages Free: 500 builds a month, 1 concurrent build, 20-minute build timeout, 20,000 files per
  site, 25 MiB per file. Source: Cloudflare Docs, "Pages limits".

## Model choice

Candidates had to be open-weight, licensed for commercial use, small enough for 16 GB of RAM and fast
enough on 4 CPU cores.

| Model | Licence | Q4 file size | Notes |
|---|---|---|---|
| Qwen3.5-4B | Apache 2.0 | about 3.0 GB (Q4_K_M) | Released March 2026; strong instruction following for its size |
| Gemma 4 E4B | Apache 2.0 | about 4.6 GB (Q4_0) | Released April 2026 |
| Qwen3.5-2B | Apache 2.0 | about 1.3 GB (Q4_K_M, Unsloth) | Faster fallback |
| Phi-4-mini (3.8B) | MIT | about 2.5 GB | Older (February 2025); kept as a reserve option |

Published CPU figures for llama.cpp on 4 cores (Q4_K_M): Qwen3.5-0.8B about 27 tokens/s and
Qwen3.5-2B about 15 tokens/s for generation (tech-insider.org comparison, September 2026). Our own
benchmark on the GitHub runner measured Qwen3.5-2B at 20 tokens/s; see docs/benchmarks/SUMMARY.md for all
three models and the reasons Qwen3.5-2B became the default.

Larger models (8B and up) were ruled out: they fit in memory but would take 15 to 30 minutes per article on
4 cores and leave little margin in the daily time budget.

The model is never trusted with facts. It writes prose from a fact sheet of verbatim source sentences, and
the checks reject any figure or year that is not in those sentences. This matters more than model choice.

## Sources

- USGS publishes RSS feeds for national news releases and technical announcements (checked: the national
  news release feed is valid RSS 2.0, with tracking parameters on links that the engine strips).
- Crossref's REST API gives new journal articles by ISSN with no key. The public pool allows 5 requests per
  rate-limit interval and 1 concurrent request; the polite pool (with a contact email) allows 10 and 3.
- Many official pages (companies, ministries, scholarship bodies) have no feed; the engine reads their
  listing pages and follows links that match a pattern set in the registry.
- Aggregators (jobs.ac.uk, EURAXESS) and trade news (MINING.COM) are used only to discover items that are
  then confirmed on the official page.

Live checks of every source run on GitHub's runner (the research environment used to build MineScope could
not reach most of these sites). Results are recorded in `data/source_status.json` after the first run.

## Monetisation

- AdSense accepts root domains and subdomains of platforms on the public suffix list (Google AdSense Help,
  "Changes to sites in AdSense", from March 2023). Developers report that AdSense declines free-platform
  subdomains such as vercel.app in practice and that a custom domain is the usual fix (dev.to article,
  2026). MineScope keeps ads switched off until approval, with no placeholder boxes.
