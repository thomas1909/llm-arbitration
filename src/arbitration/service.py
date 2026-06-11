"""End-to-end arbitration: dispatch -> disagreements -> adjudication, plus
SQLite audit trail and critic-behavior analytics."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .adjudicator import adjudicate
from .critics import Critic, default_critics
from .orchestrator import detect_disagreements, dispatch, unanimous_pass
from .schemas import Verdict, VerdictStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS arbitrations (
    arbitration_id TEXT PRIMARY KEY,
    output_excerpt TEXT NOT NULL,
    status TEXT NOT NULL,
    overall_score INTEGER NOT NULL,
    confidence REAL NOT NULL,
    verdict_json TEXT NOT NULL
);
"""


class ArbitrationService:
    def __init__(self, critics: list[Critic] | None = None,
                 db_path: str | Path = ":memory:"):
        self.critics = critics if critics is not None else default_critics()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)

    async def arbitrate(self, output: str, prompt: str = "") -> Verdict:
        critiques = await dispatch(self.critics, output, prompt)
        if unanimous_pass(critiques):
            # Short-circuit: no adjudication needed for a clean bill of health.
            verdict = adjudicate(critiques, [])
            verdict.status = VerdictStatus.passed
            verdict.summary = "Validation unanime des trois critiques — " + verdict.summary
        else:
            disagreements = detect_disagreements(critiques)
            verdict = adjudicate(critiques, disagreements)
        self._save(output, verdict)
        return verdict

    def _save(self, output: str, verdict: Verdict) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO arbitrations VALUES (?,?,?,?,?,?)",
            (verdict.arbitration_id, output[:200], verdict.status.value,
             verdict.overall_score, verdict.confidence, verdict.model_dump_json()),
        )
        self._conn.commit()

    def get(self, arbitration_id: str) -> Verdict | None:
        row = self._conn.execute(
            "SELECT verdict_json FROM arbitrations WHERE arbitration_id=?",
            (arbitration_id,)).fetchone()
        return Verdict.model_validate(json.loads(row[0])) if row else None

    def list_all(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT arbitration_id, output_excerpt, status, overall_score, confidence "
            "FROM arbitrations").fetchall()
        return [{"arbitration_id": a, "excerpt": e, "status": s,
                 "overall_score": o, "confidence": c} for a, e, s, o, c in rows]

    def analytics(self) -> dict:
        """Which critic finds the most issues, who gets overruled the most."""
        found: dict[str, int] = {}
        overruled: dict[str, int] = {}
        confirmed_count = 0
        total = 0
        for row in self._conn.execute("SELECT verdict_json FROM arbitrations"):
            verdict = Verdict.model_validate(json.loads(row[0]))
            total += 1
            for adj in verdict.confirmed_issues:
                found[adj.raised_by] = found.get(adj.raised_by, 0) + 1
                confirmed_count += 1
            for adj in verdict.dismissed_flags:
                found[adj.raised_by] = found.get(adj.raised_by, 0) + 1
                overruled[adj.raised_by] = overruled.get(adj.raised_by, 0) + 1
        return {
            "arbitrations": total,
            "issues_found_by_critic": found,
            "overruled_by_critic": overruled,
            "confirmed_issues_total": confirmed_count,
        }
