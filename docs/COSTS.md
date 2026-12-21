# Costs, dependencies and limits

The required running cost is zero. This page lists every external dependency, the free terms it is used
under, its limits, and where a cost could appear. Figures were checked against the providers' own pages in
December 2026; providers change their terms, so check again before relying on them.

## Required services

| Service | Used for | Free terms used | Limits that matter | Possible hidden cost |
|---|---|---|---|---|
| GitHub (public repository) | Code, content history, issues | Free account | Repository should stay under about 1 GB | None |
| GitHub Actions, standard hosted runners | Daily job, CI, benchmark | Free for standard runners in public repositories | 4 CPUs, 16 GB RAM, 14 GB disk per Linux job; 6 h per job; 20 concurrent jobs; schedules can be delayed or dropped under load; disabled after 60 days without repository activity | Larger runners are paid; the workflows never request them. Making the repository private would use the free private-repo minute allowance and could stop the job. |
| GitHub Actions cache | Storing llama.cpp and the model between runs | Included | 10 GB per repository; unused entries are evicted after 7 days | None (eviction only means a fresh download) |
| Cloudflare Pages Free | Hosting the site | Free plan, no card needed | 500 builds per month, 1 build at a time, 20-minute build limit, 20,000 files per site, 25 MiB per file | None at this scale. The daily job makes 1 or 2 builds a day. |
| Hugging Face Hub | Downloading the model file | Public files, no account needed | Download rate limits for anonymous users | None |

## Software (all free and open source)

| Software | Licence | Notes |
|---|---|---|
| llama.cpp (`llama-server`) | MIT | Pinned to release `b13551` in the workflows |
| Qwen3.5-2B (default model) | Apache 2.0 | Commercial use allowed; keep the licence notice. GGUF quantisation by Unsloth, same licence. |
| Gemma 4 E4B (second choice) | Apache 2.0 | Commercial use allowed |
| Qwen3.5-4B (third choice) | Apache 2.0 | GGUF quantisation by bartowski, same licence |
| Astro, @astrojs/sitemap, @astrojs/rss | MIT | |
| Pagefind (site search) | MIT | Runs at build time; no search service |
| Inter and Source Serif 4 fonts (Fontsource) | SIL Open Font Licence | Self-hosted, no Google Fonts requests |
| Python: requests, feedparser, beautifulsoup4, PyYAML, python-dateutil | Apache 2.0 / BSD / MIT | |
| Playwright (CI screenshots only) | Apache 2.0 | |

## Data sources

All sources in `config/sources.yaml` are public pages, feeds or APIs that need no key. Crossref's public
API needs no registration. Company and publisher pages are copyrighted: MineScope links to them and
summarises, and does not copy text or images. The registry records each source's restrictions.

## Optional, never required

| Item | Cost | Notes |
|---|---|---|
| Custom domain (for example minescope.com) | About USD 10 to 15 a year at registrar cost | Not needed to run. May help with AdSense approval and branding. Do not buy until you decide to. |
| Google AdSense | Free to join; Google keeps a share of ad revenue | Google accepts root domains and subdomains of platforms on the public suffix list, which includes `pages.dev`, but approval is not guaranteed. Google also reviews sites for automatically generated content, so expect a careful review. |
| Affiliate programmes | Free to join | Terms differ by country; check each before adding links |

## Model run time (measured)

The benchmark on GitHub's runner (docs/benchmarks/SUMMARY.md) measured the default model, Qwen3.5-2B, at
20 tokens per second, about 71 seconds per article draft and 2.5 GB of memory. With the daily limit of 6
drafting attempts, model time is under 10 minutes a day. A complete daily run, including downloads on a
cache miss, source reading with polite delays and the site build, is expected to take 20 to 40 minutes,
well inside the 150-minute cap.
