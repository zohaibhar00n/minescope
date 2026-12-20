import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))

from minescope.http import Fetcher, FetchError, Page  # noqa: E402

FIX = Path(__file__).parent / "fixtures"

ROUTES = {
    "https://www.survey.example.gov/feed.xml": ("feed.xml", "application/rss+xml"),
    "https://www.survey.example.gov/news/critical-mineral-database-update": ("news.html", "text/html"),
    "https://www.test-university.ac.uk/phd": ("listing.html", "text/html"),
    "https://www.test-university.ac.uk/phd/ree-flotation": ("phd.html", "text/html"),
    "https://www.test-university.ac.uk/apply/phd-ree-flotation": ("phd.html", "text/html"),
}


class FakeFetcher(Fetcher):
    def __init__(self):
        super().__init__("MineScopeBot/test", per_host_delay=0, retries=0)
        self.down: set[str] = set()

    def get(self, url, *, params=None, check_robots=True, accept=""):
        key = url.split("?")[0].rstrip("/")
        self.log.append({"url": url})
        if key in self.down or key not in ROUTES:
            raise FetchError(f"no route {url}")
        name, ctype = ROUTES[key]
        return Page(url=key, status=200, text=(FIX / name).read_text(), content_type=ctype)

    def check_link(self, url):
        key = url.split("?")[0].rstrip("/")
        return 200 if key in ROUTES and key not in self.down else 404


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    for f in ("engine.yaml", "site.json", "categories.json", "official_domains.yaml"):
        shutil.copy(REPO / "config" / f, root / "config" / f)
    eng = yaml.safe_load((root / "config" / "engine.yaml").read_text())
    eng["quality"]["min_words"] = {k: 120 for k in eng["quality"]["min_words"]}
    eng["http"]["per_host_delay_seconds"] = 0
    (root / "config" / "engine.yaml").write_text(yaml.safe_dump(eng))
    sources = {"sources": [
        {"id": "test-survey", "name": "Test Survey", "publisher": "Test Geological Survey", "category": "critical-minerals",
         "url": "https://www.survey.example.gov/news", "method": "rss", "feed": "https://www.survey.example.gov/feed.xml",
         "tier": "primary", "reliability": 5, "keywords": ["mineral", "lithium"]},
        {"id": "test-uni", "name": "Test University PhDs", "publisher": "Test University", "category": "scholarships",
         "url": "https://www.test-university.ac.uk/phd", "method": "html", "feed": "https://www.test-university.ac.uk/phd",
         "link_pattern": r"^https://www\.test-university\.ac\.uk/phd/[a-z-]+$", "tier": "primary", "reliability": 5},
    ]}
    (root / "config" / "sources.yaml").write_text(yaml.safe_dump(sources))
    (root / "content" / "articles").mkdir(parents=True)
    monkeypatch.setenv("MINESCOPE_ROOT", str(root))
    monkeypatch.setenv("MINESCOPE_NOW", "2026-12-20T02:17:00+00:00")
    return root
