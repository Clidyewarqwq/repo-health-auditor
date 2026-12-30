"""Configuration: TOML file + defaults.

Example (see examples/config.toml)::

    [weights]
    license = 2.0          # override a check weight, 0 disables it

    [thresholds]
    stale_days = 90
    readme_min_chars = 400

    [ignore]
    checks = ["contributors"]
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    weights: dict[str, float] = field(default_factory=dict)
    ignored: set[str] = field(default_factory=set)
    stale_days: int = 90
    maintained_days: int = 90
    readme_min_chars: int = 400
    max_open_issue_age_days: int = 365

    @classmethod
    def load(cls, path: str | Path | None) -> "Config":
        cfg = cls()
        if path is None:
            return cfg
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        for key, value in data.get("weights", {}).items():
            cfg.weights[key] = float(value)
        cfg.ignored = set(data.get("ignore", {}).get("checks", []))
        thresholds = data.get("thresholds", {})
        for name in (
            "stale_days",
            "maintained_days",
            "readme_min_chars",
            "max_open_issue_age_days",
        ):
            if name in thresholds:
                setattr(cfg, name, int(thresholds[name]))
        return cfg

    def weight_for(self, check_id: str, default: float) -> float:
        return self.weights.get(check_id, default)
