# CLAUDE.md — Arbitration (BASWE Project 5)

## Goal
Multi-critic arbitration: 3 specialized critics run in parallel on any LLM
output, a disagreement detector compares them, an adjudicator resolves into a
confidence-scored Verdict. SQLite audit + critic-behavior analytics. FastAPI.

## Stack
Python 3.11 · `uv` · Pydantic v2 · asyncio · FastAPI · SQLite · pytest · ruff.

## Modules (`src/arbitration/`)
- **schemas.py** — Dimension, Issue (quote/problem/severity/verifiable),
  Critique (score 1-5, self_confidence, failed), Disagreement,
  AdjudicatedIssue (confirmed + reasoning), Verdict (1-10, status pass/flagged/fail,
  confirmed_issues, dismissed_flags, degraded).
- **critics.py** — AccuracyCritic (arithmetic regex check, % sums, absolutes),
  LogicCritic (est X / n'est pas X contradiction, circular "donc", premise-less
  conclusion), CompletenessCritic (sub-question token recall < 0.25 = gap).
  `Critic` Protocol — swap in LLM-backed critics per dimension.
- **orchestrator.py** — dispatch() asyncio.gather fan-out; failed critic ->
  Critique(failed=True) (graceful degradation); detect_disagreements (score gap
  >=3, severe issues seen by one only); unanimous_pass short-circuit.
- **adjudicator.py** — evidence-based: verifiable -> confirmed; severity>=4 +
  confident critic -> confirmed; minor unverifiable uncorroborated -> dismissed
  (with reasoning). Score = mean(critic scores)*2 - penalties. Confidence *0.7
  if degraded, *0.9 if disagreements.
- **service.py** — ArbitrationService.arbitrate() end-to-end + SQLite audit +
  analytics() (issues found / overruled per critic).
- **api.py** — POST /v1/arbitrate(+/batch), GET /v1/arbitrations[/{id}],
  GET /v1/analytics.

## Commands
```bash
uv sync --extra dev --link-mode=copy
uv run --no-sync pytest -v
uv run --no-sync ruff check .
$env:ARBITRATION_AUTOSTART="1"; uv run --no-sync uvicorn arbitration.api:app --port 8400
```

## Hard rules
- Tests never hit a network; critics are deterministic offline.
- Mechanical evidence (verifiable=True) is NEVER dismissed by the adjudicator.
- A failed critic degrades confidence but never blocks the verdict.
- ruff + pytest green before stopping.
