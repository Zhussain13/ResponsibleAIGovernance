"""SQLite persistence for the AI inventory and the audit chain (stdlib only)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .audit import AuditEvent, AuditLog
from .models import Intake

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory (
    id TEXT PRIMARY KEY, name TEXT, asset_type TEXT, domain TEXT,
    regulatory_class TEXT, tier TEXT, risk_score REAL, state TEXT, intake_json TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY, case_id TEXT, actor TEXT, action TEXT, data TEXT,
    timestamp TEXT, prev_hash TEXT, hash TEXT
);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def save_engine(self, engine) -> None:
        with self.db:
            for c in engine.cases.values():
                self.db.execute(
                    "INSERT OR REPLACE INTO inventory VALUES (?,?,?,?,?,?,?,?,?)",
                    (c.id, c.intake.name, c.intake.asset_type.value, c.intake.domain,
                     c.triage.regulatory_class.value if c.triage else None,
                     c.triage.governance_tier.value if c.triage else None,
                     c.triage.risk_score if c.triage else None, c.state.value, c.intake.model_dump_json()))
            have = self.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
            for e in engine.audit.events[have:]:
                self.db.execute("INSERT INTO audit VALUES (?,?,?,?,?,?,?,?)",
                                (e.seq, e.case_id, e.actor, e.action, json.dumps(e.data, default=str),
                                 e.timestamp, e.prev_hash, e.hash))

    def load_audit(self) -> AuditLog:
        rows = self.db.execute("SELECT seq, case_id, actor, action, data, timestamp, prev_hash, hash "
                               "FROM audit ORDER BY seq").fetchall()
        return AuditLog([AuditEvent(r[0], r[1], r[2], r[3], json.loads(r[4]), r[5], r[6], r[7]) for r in rows])

    def inventory(self) -> list[dict]:
        cur = self.db.execute("SELECT id, name, asset_type, domain, regulatory_class, tier, risk_score, state "
                              "FROM inventory ORDER BY id")
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def intakes(self) -> list[Intake]:
        return [Intake.model_validate_json(r[0]) for r in self.db.execute("SELECT intake_json FROM inventory")]
