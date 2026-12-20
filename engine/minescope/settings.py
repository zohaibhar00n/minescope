"""Loads repository configuration. Paths are relative to the repository root."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("MINESCOPE_ROOT")
    if env:
        return Path(env).resolve()
    p = (start or Path(__file__)).resolve()
    for parent in [p, *p.parents]:
        if (parent / "config" / "engine.yaml").exists():
            return parent
    raise RuntimeError("Could not find the MineScope repository root (config/engine.yaml).")


@dataclass
class Settings:
    root: Path
    engine: dict[str, Any]
    site: dict[str, Any]
    categories: list[dict[str, Any]]
    registry: dict[str, Any]
    institution_domains: list[str] = field(default_factory=list)

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    @property
    def category_keys(self) -> list[str]:
        return [c["key"] for c in self.categories]


def load_settings(root: Path | None = None) -> Settings:
    root = root or find_root()
    engine = yaml.safe_load((root / "config" / "engine.yaml").read_text(encoding="utf-8"))
    site = json.loads((root / "config" / "site.json").read_text(encoding="utf-8"))
    categories = json.loads((root / "config" / "categories.json").read_text(encoding="utf-8"))
    registry = yaml.safe_load((root / "config" / "sources.yaml").read_text(encoding="utf-8"))
    inst_file = root / "config" / "official_domains.yaml"
    inst = yaml.safe_load(inst_file.read_text(encoding="utf-8")) if inst_file.exists() else {}
    return Settings(root=root, engine=engine, site=site, categories=categories, registry=registry,
                    institution_domains=list((inst or {}).get("domains", [])))
