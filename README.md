# MineScope

Mining Intelligence. Research. Opportunities.

MineScope is a publication about mining, critical minerals, lithium, mineral processing, mining research, and the scholarships and jobs open to mining and mineral engineers. A scheduled job on GitHub's servers reads official sources every morning, drafts articles with an open-source language model running on that same temporary server, checks every figure and link against the sources, and publishes only the articles that pass. Everything else goes to a hold queue. The website is a static Astro site on Cloudflare Pages.

The daily job does not need your laptop or phone, a paid AI service or any paid hosting.

## Repository layout

| Path | What it holds |
|---|---|
| `site/` | The Astro website (pages, layout, styles) |
| `content/articles/` | Published articles, one Markdown file each |
| `content/pages/` | About and policy pages |
| `content/founder/` | Founder profile and portfolio (published only after approval) |
| `config/` | Site settings, categories, source registry, engine settings, official domains |
| `engine/` | The Python research, writing, checking and publishing engine, with tests |
| `data/` | Run reports, quality reports, hold queue, source status, history, run state |
| `scripts/` | Runner helpers (llama.cpp install, model download, deployment check, site checks) |
| `.github/workflows/` | CI, the daily job and the model benchmark |
| `docs/` | Setup guide, architecture, research notes, costs, operations |

## Start here

- [Setup guide](docs/SETUP.md): the exact GitHub and Cloudflare steps.
- [Operations](docs/OPERATIONS.md): what happens each day, the hold queue, recovery.
- [Architecture](docs/ARCHITECTURE.md): how the pieces fit, data models, security controls.
- [Costs and limits](docs/COSTS.md): every dependency, its free-tier terms and its limits.
- [Phase 1 research](docs/RESEARCH.md): the findings behind the technical choices.

## Running locally (optional)

```bash
python3 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt -r engine/requirements-dev.txt
cd engine && ../.venv/bin/python -m pytest -q tests     # offline tests
../.venv/bin/python -m minescope validate                 # config and content check
cd ../site && npm ci && npm run build                     # build the website into site/dist
```
