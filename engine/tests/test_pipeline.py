import json
import os

import yaml

from conftest import FakeFetcher
from scripted import ScriptedBackend
from minescope.llm import MockBackend
from minescope.maintenance import run_maintenance
from minescope.pipeline import Pipeline
from minescope.report import write_report
from minescope.settings import load_settings
from minescope.store import Store, load_markdown


def run(backend, **kw):
    s = load_settings()
    p = Pipeline(s, FakeFetcher(), backend, **kw)
    res = p.run()
    write_report(s, res)
    return s, res


def test_publishes_verified_articles(repo):
    s, res = run(ScriptedBackend())
    decisions = {a.source_id: a for a in res.attempts}
    assert decisions["test-survey"].decision == "published", decisions["test-survey"].reasons
    assert decisions["test-uni"].decision == "published", decisions["test-uni"].reasons
    files = list((repo / "content" / "articles").rglob("*.md"))
    assert len(files) == 2
    for f in files:
        fm, body = load_markdown(f)
        assert fm["sources"] and fm["contentId"] and fm["qualityScore"] >= 85
        assert "[F" not in body               # citation markers removed before publishing
        if fm["type"] == "scholarship":
            o = fm["opportunity"]
            assert o["deadline"] == "2027-01-31" and o["status"] == "open" and o["deadlineTimezone"] == "GMT"
            assert o["applyUrl"].startswith("https://www.test-university.ac.uk/")
    # the picnic item was filtered out by source keywords
    assert all("picnic" not in a.url for a in res.attempts)
    status = json.loads((repo / "data" / "status.json").read_text())
    assert status["last_published"] == 2


def test_rerun_is_idempotent(repo):
    run(ScriptedBackend())
    s, res2 = run(ScriptedBackend())
    assert not [a for a in res2.attempts if a.decision == "published"]
    assert len(list((repo / "content" / "articles").rglob("*.md"))) == 2


def test_copied_text_is_held(repo):
    # the mock backend pastes source sentences: originality check must hold it
    s, res = run(MockBackend())
    assert all(a.decision != "published" for a in res.attempts)
    held = [a for a in res.attempts if a.decision == "held"]
    assert held and any("original_wording" in r for a in held for r in a.reasons)
    assert list((repo / "data" / "holds").rglob("*.quality.json"))


def test_invented_figure_is_held(repo, monkeypatch):
    import scripted
    monkeypatch.setattr(scripted, "NEWS", scripted.NEWS.replace("raising the total to 11,860", "raising the total to 12,900"))
    s, res = run(ScriptedBackend())
    news = [a for a in res.attempts if a.source_id == "test-survey"][0]
    assert news.decision == "held"
    assert any("no_unsupported_figures" in r for r in news.reasons)


def test_no_model_defers_without_marking_seen(repo):
    s, res = run(None)
    assert {a.decision for a in res.attempts} <= {"deferred", "skipped"}
    st = Store(s)
    assert not any(v["status"] in ("published", "held") for v in st.seen.values())


def test_test_mode_marks_articles(repo):
    run(ScriptedBackend(), test_mode=True)
    for f in (repo / "content" / "articles").rglob("*.md"):
        fm, _ = load_markdown(f)
        assert fm["test"] is True


def test_maintenance_closes_expired_and_records_history(repo, monkeypatch):
    run(ScriptedBackend())
    monkeypatch.setenv("MINESCOPE_NOW", "2027-02-03T02:17:00+00:00")
    s = load_settings()
    rep = run_maintenance(s, FakeFetcher(), Store(s), check_remote=False)
    assert len(rep["closed"]) == 1
    art = [f for f in (repo / "content" / "articles").rglob("*.md") if load_markdown(f)[0]["type"] == "scholarship"][0]
    fm, _ = load_markdown(art)
    assert fm["opportunity"]["status"] == "closed"
    assert fm["changelog"][-1]["note"].startswith("Marked closed")
    assert fm["opportunity"]["deadline"] == "2027-01-31"     # date stays a string after a load/save cycle
    hist = list((repo / "data" / "history").glob("*.jsonl"))
    assert hist and "closed" in hist[0].read_text()


def test_maintenance_marks_unreachable_page_unverified(repo, monkeypatch):
    run(ScriptedBackend())
    s = load_settings()
    f = FakeFetcher()
    f.down.add("https://www.test-university.ac.uk/apply/phd-ree-flotation")
    for day in ("2026-12-21T03:00:00+00:00", "2026-12-22T03:00:00+00:00"):
        monkeypatch.setenv("MINESCOPE_NOW", day)
        rep = run_maintenance(s, f, Store(s), check_remote=True)
    assert rep["unreachable"]
