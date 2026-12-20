"""Model benchmark on fixed tasks: load time, speed, memory, figure fidelity, citation use, JSON validity."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .facts import Fact
from .llm import LlamaCppBackend, find_server_binary
from .quality import MARKER_RE, _plain, flesch_reading_ease, unsupported_numbers
from .settings import Settings
from .util import iso, now_utc, numbers_in, words, write_json, write_text
from . import writer


def _rss_mb(pid: int) -> float:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def run_benchmark(s: Settings, model_path: str, model_id: str, out_dir: str) -> int:
    fixtures = json.loads((Path(__file__).parent / "bench_fixtures.json").read_text())
    m = s.engine["model"]
    server = find_server_binary()
    if not server:
        raise SystemExit("llama-server not found")
    b = LlamaCppBackend(server, Path(model_path), ctx=m["context_size"], threads=m["threads"],
                        timeout=m["request_timeout_seconds"], model_id=model_id)
    t0 = time.monotonic()
    b.start()
    results = {"model_id": model_id, "model_file": Path(model_path).name,
               "model_size_mb": round(Path(model_path).stat().st_size / 1e6), "load_seconds": round(time.monotonic() - t0, 1),
               "runner": {"cpus": os.cpu_count()}, "date": iso(now_utc()), "tasks": []}
    try:
        for task in fixtures["tasks"]:
            facts = [Fact(id=f"F{i}", claim=t, evidence=t, source_title=task["source_title"], source_url="https://example.org",
                          publisher=task["publisher"], published=None, retrieved=iso(now_utc())) for i, t in enumerate(task["facts"], 1)]
            t1 = time.monotonic()
            d = writer.write_draft(b, task["kind"], facts, task["source_title"], task["publisher"],
                                   max_tokens=m["max_tokens_article"], temperature=m["temperature"])
            secs = time.monotonic() - t1
            corpus = " ".join(task["facts"]) + " " + task["source_title"]
            bad = unsupported_numbers(d.body, corpus, set())
            plain = _plain(d.body)
            c1 = d.completions[0]
            gen_tps = c1.timings.get("predicted_per_second") or (c1.completion_tokens / c1.seconds if c1.seconds else 0)
            pp_tps = c1.timings.get("prompt_per_second", 0)
            results["tasks"].append({
                "kind": task["kind"], "seconds": round(secs, 1), "words": len(words(plain)),
                "completion_tokens": c1.completion_tokens, "prompt_tokens": c1.prompt_tokens,
                "generation_tokens_per_s": round(gen_tps, 2), "prompt_tokens_per_s": round(pp_tps, 2),
                "unsupported_figures": bad, "fact_markers": len(MARKER_RE.findall(d.body)),
                "sections": d.body.count("\n## "), "flesch": round(flesch_reading_ease(plain), 1),
                "meta_json_valid": bool(d.meta.get("title")), "title": d.meta.get("title"),
                "draft": d.body,
            })
    finally:
        results["peak_rss_mb"] = round(_rss_mb(b.proc.pid) if b.proc else 0)
        b.close()
    tasks = results["tasks"]
    results["summary"] = {
        "avg_generation_tokens_per_s": round(sum(t["generation_tokens_per_s"] for t in tasks) / max(1, len(tasks)), 2),
        "avg_seconds_per_article": round(sum(t["seconds"] for t in tasks) / max(1, len(tasks)), 1),
        "tasks_with_unsupported_figures": sum(1 for t in tasks if t["unsupported_figures"]),
        "json_valid": sum(1 for t in tasks if t["meta_json_valid"]),
        "avg_words": round(sum(t["words"] for t in tasks) / max(1, len(tasks))),
    }
    out = s.root / out_dir
    write_json(out / f"{model_id}.json", results)
    md = [f"# Benchmark: {model_id}", "", f"- File: {results['model_file']} ({results['model_size_mb']} MB)",
          f"- Load time: {results['load_seconds']} s; peak memory: {results['peak_rss_mb']} MB", ""]
    md += ["| Task | Seconds | Words | Gen tok/s | Unsupported figures | Markers | JSON |", "|---|---|---|---|---|---|---|"]
    for t in tasks:
        md.append(f"| {t['kind']} | {t['seconds']} | {t['words']} | {t['generation_tokens_per_s']} | {len(t['unsupported_figures'])} | {t['fact_markers']} | {t['meta_json_valid']} |")
    md += ["", "## Drafts", ""]
    for t in tasks:
        md += [f"### {t['kind']}: {t['title']}", "", t["draft"], ""]
    write_text(out / f"{model_id}.md", "\n".join(md) + "\n")
    print(json.dumps(results["summary"], indent=2))
    return 0
