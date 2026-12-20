"""Daily run reports: data/reports/YYYY/YYYY-MM-DD.json and .md, plus data/status.json."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .pipeline import RunResult
from .settings import Settings
from .util import iso, now_utc, read_json, write_json, write_text


def write_report(settings: Settings, result: RunResult, extra: dict[str, Any] | None = None) -> str:
    result.finished = iso(now_utc())
    day = now_utc().date()
    data = asdict(result) | (extra or {})
    base = settings.path("data", "reports", str(day.year))
    # several runs a day (retries, manual runs) each get their own file
    n = 1
    while (base / f"{day.isoformat()}-run{n}.json").exists():
        n += 1
    stem = f"{day.isoformat()}-run{n}"
    write_json(base / f"{stem}.json", data)

    pub = [a for a in result.attempts if a.decision == "published"]
    held = [a for a in result.attempts if a.decision == "held"]
    other = [a for a in result.attempts if a.decision not in ("published", "held")]
    lines = [f"# MineScope run report, {day.isoformat()} (run {n})", "",
             f"- Mode: {result.mode}", f"- Model backend: {result.backend}",
             f"- Started {result.started}, finished {result.finished}",
             f"- Sources read: {result.sources_ok} ok, {result.sources_failed} failed",
             f"- Items found: {result.items_found}; candidates after filtering: {result.candidates}",
             f"- Published: {len(pub)}; held: {len(held)}; skipped or deferred: {len(other)}",
             f"- HTTP requests: {result.requests_made}", ""]
    if pub:
        lines += ["## Published", ""] + [f"- {a.title} (score {a.score}) `{a.path}`" for a in pub] + [""]
    if held:
        lines += ["## Held for review", ""]
        for a in held:
            lines.append(f"- {a.title} (score {a.score}): " + "; ".join(a.reasons[:4]))
        lines.append("")
    if other:
        lines += ["## Skipped or deferred", ""] + [f"- [{a.decision}] {a.title[:90]}: {'; '.join(a.reasons[:2])}" for a in other] + [""]
    if result.source_errors:
        lines += ["## Source errors", ""] + [f"- {k}: {v}" for k, v in sorted(result.source_errors.items())] + [""]
    m = result.maintenance
    if m:
        lines += ["## Maintenance", "",
                  f"- Opportunities re-checked: {m.get('rechecked', 0)}",
                  f"- Closed after deadline: {len(m.get('closed', []))}",
                  f"- Deadline changes recorded: {len(m.get('deadline_changes', []))}",
                  f"- Marked unverified (page unreachable): {len(m.get('unreachable', []))}",
                  f"- Broken source links found: {len(m.get('broken_source_links', []))}",
                  f"- Possible duplicates: {len(m.get('duplicates', []))}",
                  f"- Related links refreshed: {m.get('related_updated', 0)}",
                  f"- Guides due for review: {len(m.get('review_due', []))}", ""]
    if result.errors:
        lines += ["## Errors", ""] + [f"- {e}" for e in result.errors] + [""]
    if extra:
        for k, v in extra.items():
            lines.append(f"- {k}: {v}")
    write_text(base / f"{stem}.md", "\n".join(lines) + "\n")

    status = read_json(settings.path("data", "status.json"), {})
    healthy = not result.errors and result.sources_ok > 0
    status.update({"last_run": result.finished, "last_mode": result.mode, "last_report": f"data/reports/{day.year}/{stem}.md",
                   "last_published": len(pub), "last_held": len(held), "last_errors": len(result.errors)})
    if healthy and result.mode == "production":
        status["last_success"] = result.finished
    status["consecutive_failures"] = 0 if healthy else int(status.get("consecutive_failures", 0)) + 1
    write_json(settings.path("data", "status.json"), status)
    return f"data/reports/{day.year}/{stem}.md"
