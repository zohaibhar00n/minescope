"""Command line: python -m minescope <command> [options]."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

from .http import Fetcher
from .llm import LlamaCppBackend, MockBackend, find_server_binary
from .settings import load_settings


def make_fetcher(s, offline: bool = False) -> Fetcher:
    h = s.engine["http"]
    return Fetcher(s.engine["user_agent"], timeout=h["timeout_seconds"], max_bytes=h["max_bytes"],
                   per_host_delay=h["per_host_delay_seconds"], retries=h["retries"], offline=offline)


def make_backend(s, kind: str, model_path: str | None):
    if kind == "none":
        return None
    if kind == "mock":
        return MockBackend()
    m = s.engine["model"]
    server = find_server_binary()
    if not server:
        raise SystemExit("llama-server not found (set LLAMA_SERVER)")
    path = Path(model_path or os.environ.get("MINESCOPE_MODEL", ""))
    b = LlamaCppBackend(server, path, ctx=m["context_size"], threads=m["threads"], timeout=m["request_timeout_seconds"],
                        model_id=path.name)
    b.start()
    return b


def cmd_run(a) -> int:
    from .maintenance import run_maintenance
    from .pipeline import Pipeline
    from .report import write_report
    from .store import RunLock

    s = load_settings()
    fetcher = make_fetcher(s)
    run_id = os.environ.get("GITHUB_RUN_ID", f"local-{int(time.time())}")
    backend = None
    extra = {}
    try:
        backend = make_backend(s, a.backend, a.model)
        if backend is not None and hasattr(backend, "load_seconds"):
            extra["model_load_seconds"] = round(backend.load_seconds, 1)
            extra["model_file"] = Path(backend.model_path).name
    except Exception as e:  # noqa: BLE001 - keep researching and maintaining even without a model
        logging.error("model unavailable: %s", e)
        extra["model_error"] = str(e)[:300]
        backend = None
    try:
        with RunLock(s, run_id):
            p = Pipeline(s, fetcher, backend, test_mode=a.test, dry_run=a.dry_run, max_articles=a.max_articles,
                         time_budget_s=a.time_budget * 60)
            result = p.run() if not a.maintenance_only else p.result
            if not a.skip_maintenance and not a.dry_run:
                result.maintenance = run_maintenance(s, fetcher, p.store, check_remote=True)
            if extra.get("model_error"):
                result.errors.append("model: " + extra["model_error"])
            import resource
            extra["engine_peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
            if backend is not None and hasattr(backend, "peak_rss_mb"):
                extra["model_server_peak_rss_mb"] = backend.peak_rss_mb()
            gen = [x.model_stats for x in result.attempts if x.model_stats]
            if gen:
                extra["model_seconds_total"] = round(sum(g.get("seconds", 0) for g in gen), 1)
                extra["model_tokens_generated"] = sum(g.get("completion_tokens", 0) for g in gen)
            report = write_report(s, result, extra)
    finally:
        if backend is not None:
            backend.close()
    try:
        print((s.root / report).read_text(encoding="utf-8"))
    except OSError:
        pass
    if a.dry_run:
        # show dry-run drafts and their check results in the job log
        for att in result.attempts:
            if not att.decision.startswith("dry-run"):
                continue
            q = (s.root / "data" / "quality").rglob(f"{att.content_id}.json")
            for qp in q:
                qd = json.loads(qp.read_text())
                print(f"\n===== DRY-RUN DRAFT {att.content_id}: {qd.get('title')} | score {qd.get('score')} | {qd.get('decision')}")
                for c in qd.get("checks", []):
                    print(f"  [{'ok' if c['passed'] else 'FAIL'}] {c['name']}: {str(c['detail'])[:160]}")
                print("  source:", (qd.get("item") or {}).get("url"))
                print(qd.get("draft_with_markers", "")[:6000])
    print(json.dumps({"report": report, "published": [x.path for x in result.attempts if x.decision == "published"],
                      "held": [x.content_id for x in result.attempts if x.decision == "held"],
                      "errors": result.errors}, indent=2))
    return 0


def cmd_sources(a) -> int:
    from .sources import SourceStatus, load_sources, read_source
    from .util import now_utc
    from datetime import timedelta
    s = load_settings()
    f = make_fetcher(s)
    st = SourceStatus(s)
    rows = []
    for src in load_sources(s):
        if a.only and src.id not in a.only:
            continue
        try:
            items = read_source(src, f, now_utc() - timedelta(days=30))
            st.record(src, True, len(items))
            rows.append((src.id, "ok", len(items), items[0].title[:70] if items else ""))
        except Exception as e:  # noqa: BLE001
            st.record(src, False, error=str(e))
            rows.append((src.id, "FAIL", 0, str(e)[:90]))
    st.save()
    for r in rows:
        print(f"{r[0]:32} {r[1]:5} {r[2]:4} {r[3]}")
    ok = sum(1 for r in rows if r[1] == "ok")
    print(f"\n{ok}/{len(rows)} sources answered")
    return 0


def cmd_maintain(a) -> int:
    from .maintenance import run_maintenance
    from .store import Store
    s = load_settings()
    rep = run_maintenance(s, make_fetcher(s), Store(s), check_remote=not a.offline)
    print(json.dumps(rep, indent=2, default=str))
    return 0


def cmd_benchmark(a) -> int:
    from .benchmark import run_benchmark
    s = load_settings()
    return run_benchmark(s, a.model, a.model_id, a.out)


def cmd_validate(a) -> int:
    """Validate configuration and every article's front matter without network access."""
    from .sources import load_sources
    from .store import Store
    s = load_settings()
    errors = []
    srcs = load_sources(s)
    keys = set(s.category_keys)
    ids = set()
    for art in Store(s).all_articles():
        fm = art.fm
        cid = fm.get("contentId")
        if not cid:
            errors.append(f"{art.path}: missing contentId")
        elif cid in ids:
            errors.append(f"{art.path}: duplicate contentId {cid}")
        ids.add(cid)
        if fm.get("category") not in keys:
            errors.append(f"{art.path}: unknown category")
        if not fm.get("sources"):
            errors.append(f"{art.path}: no sources")
    print(f"{len(srcs)} sources, {len(ids)} articles, {len(errors)} problems")
    for e in errors:
        print(" -", e)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="minescope")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="daily research, writing, checks, publishing and maintenance")
    r.add_argument("--backend", choices=["llama", "mock", "none"], default="llama")
    r.add_argument("--model", help="path to the GGUF model file")
    r.add_argument("--test", action="store_true", help="mark new articles as test articles (shown on the test site only)")
    r.add_argument("--dry-run", action="store_true", help="write drafts to data/dryrun instead of publishing")
    r.add_argument("--max-articles", type=int)
    r.add_argument("--time-budget", type=int, default=75, help="minutes allowed for drafting")
    r.add_argument("--skip-maintenance", action="store_true")
    r.add_argument("--maintenance-only", action="store_true")
    r.set_defaults(fn=cmd_run)
    so = sub.add_parser("sources", help="check every source in the registry")
    so.add_argument("--only", nargs="*")
    so.set_defaults(fn=cmd_sources)
    m = sub.add_parser("maintain", help="run maintenance only")
    m.add_argument("--offline", action="store_true")
    m.set_defaults(fn=cmd_maintain)
    b = sub.add_parser("benchmark", help="benchmark a model on fixed article tasks")
    b.add_argument("--model", required=True)
    b.add_argument("--model-id", required=True)
    b.add_argument("--out", default="docs/benchmarks")
    b.set_defaults(fn=cmd_benchmark)
    v = sub.add_parser("validate", help="offline validation of config and content")
    v.set_defaults(fn=cmd_validate)
    a = ap.parse_args(argv)
    return a.fn(a)
