"""Load and validate the YAML governance configuration."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .conditions import validate
from .models import Obligation, Question

DEFAULT_DIR = Path(__file__).parent / "config"


@dataclass
class Config:
    triage: dict[str, Any]
    routing: dict[str, Any]
    questions: list[Question]
    obligations: list[Obligation]
    oversight: dict[str, Any]
    source_dir: Path = field(default=DEFAULT_DIR)

    @property
    def specialists(self) -> dict[str, dict[str, Any]]:
        return self.routing["specialists"]


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_config(directory: str | Path | None = None) -> Config:
    d = Path(directory) if directory else DEFAULT_DIR
    triage = _load(d / "triage.yaml")
    routing = _load(d / "routing.yaml")
    questions = [Question(**q) for q in _load(d / "questions.yaml")["questions"]]
    obligations = [Obligation(**o) for o in _load(d / "obligations.yaml")["obligations"]]
    oversight = _load(d / "oversight.yaml")
    cfg = Config(triage, routing, questions, obligations, oversight, d)
    check_config(cfg)
    return cfg


def check_config(cfg: Config) -> None:
    """Static consistency checks. Raises ValueError with all problems found."""
    problems: list[str] = []

    weights = sum(v["weight"] for v in cfg.triage["dimensions"].values())
    if abs(weights - 1.0) > 1e-6:
        problems.append(f"triage dimension weights sum to {weights:.3f}, expected 1.0")

    for f in cfg.triage.get("floors", []):
        validate(f["when"])
    for r in cfg.routing["rules"]:
        validate(r["when"])
        if r["specialist"] not in cfg.specialists:
            problems.append(f"routing rule {r['id']} names unknown specialist {r['specialist']}")

    obligation_ids = {o.id for o in cfg.obligations}
    if len(obligation_ids) != len(cfg.obligations):
        problems.append("duplicate obligation ids")
    seen: set[str] = set()
    covered: set[str] = set()
    for q in cfg.questions:
        validate(q.when)
        if q.id in seen:
            problems.append(f"duplicate question id {q.id}")
        seen.add(q.id)
        for ob in q.obligations:
            if ob not in obligation_ids:
                problems.append(f"question {q.id} references unknown obligation {ob}")
            covered.add(ob)
        if q.requires_specialist and q.requires_specialist not in cfg.specialists:
            problems.append(f"question {q.id} requires unknown specialist {q.requires_specialist}")
    for o in cfg.obligations:
        validate(o.when)
        if o.id not in covered:
            problems.append(f"obligation {o.id} is not evidenced by any question")

    if problems:
        raise ValueError("Invalid RAIFlow configuration:\n  - " + "\n  - ".join(problems))
