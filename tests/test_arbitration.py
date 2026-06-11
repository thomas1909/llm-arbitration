"""Critics, parallel dispatch, disagreements, adjudication, API."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from arbitration.adjudicator import adjudicate
from arbitration.api import create_app
from arbitration.critics import (
    AccuracyCritic,
    CompletenessCritic,
    LogicCritic,
    default_critics,
)
from arbitration.orchestrator import detect_disagreements, dispatch, unanimous_pass
from arbitration.schemas import VerdictStatus
from arbitration.service import ArbitrationService

FACTUAL_ERROR = (
    "Le budget total se répartit ainsi : 40% pour le matériel, 35% pour le "
    "logiciel et 35% pour les services. Par ailleurs 12 + 30 = 52 employés "
    "ont été formés."
)
LOGIC_FLAW = (
    "Ce fournisseur est fiable. Pourtant ce fournisseur n'est pas fiable "
    "quand les délais sont courts. Il est performant donc il est performant."
)
INCOMPLETE_PROMPT = (
    "Quels sont les avantages du télétravail pour les salariés ? "
    "Et quels sont les inconvénients pour la cohésion des équipes managériales ?"
)
INCOMPLETE_ANSWER = (
    "Les avantages du télétravail pour les salariés sont la flexibilité des "
    "horaires et la réduction des trajets quotidiens."
)
GOOD_ANSWER = "La capitale de l'Italie est Rome, qui compte environ 2,7 millions d'habitants."


def test_accuracy_critic_catches_planted_errors():
    critique = AccuracyCritic().critique(FACTUAL_ERROR)
    assert any("arithmétique" in i.problem for i in critique.issues)
    assert any("pourcentages" in i.problem for i in critique.issues)
    assert all(i.verifiable for i in critique.issues if i.severity >= 4)
    assert critique.score <= 2


def test_logic_critic_catches_contradiction_and_circularity():
    critique = LogicCritic().critique(LOGIC_FLAW)
    problems = " | ".join(i.problem for i in critique.issues)
    assert "contradiction" in problems
    assert "circulaire" in problems


def test_completeness_critic_finds_the_gap():
    critique = CompletenessCritic().critique(INCOMPLETE_ANSWER, INCOMPLETE_PROMPT)
    assert critique.issues, "the second sub-question is not addressed"
    assert critique.score < 5


def test_parallel_dispatch_and_graceful_degradation():
    class ExplodingCritic:
        name = "boom-critic"
        dimension = AccuracyCritic.dimension

        def critique(self, output, prompt=""):
            raise RuntimeError("API down")

    critiques = asyncio.run(dispatch(
        [AccuracyCritic(), ExplodingCritic(), CompletenessCritic()],
        GOOD_ANSWER, ""))
    assert len(critiques) == 3
    failed = [c for c in critiques if c.failed]
    assert len(failed) == 1 and failed[0].critic_name == "boom-critic"
    verdict = adjudicate(critiques, detect_disagreements(critiques))
    assert verdict.degraded


def test_unanimous_pass_short_circuits():
    critiques = asyncio.run(dispatch(default_critics(), GOOD_ANSWER, ""))
    assert unanimous_pass(critiques)


@pytest.mark.parametrize("output,expected_status", [
    (FACTUAL_ERROR, VerdictStatus.failed),
    (GOOD_ANSWER, VerdictStatus.passed),
])
def test_service_end_to_end(output, expected_status):
    service = ArbitrationService(db_path=":memory:")
    verdict = asyncio.run(service.arbitrate(output))
    assert verdict.status == expected_status
    stored = service.get(verdict.arbitration_id)
    assert stored is not None and stored.overall_score == verdict.overall_score


def test_disagreement_detected_between_critics():
    critiques = asyncio.run(dispatch(default_critics(), FACTUAL_ERROR, ""))
    disagreements = detect_disagreements(critiques)
    assert disagreements, "accuracy finds severe issues the others do not"


def test_analytics_track_critic_behaviour():
    service = ArbitrationService(db_path=":memory:")
    asyncio.run(service.arbitrate(FACTUAL_ERROR))
    asyncio.run(service.arbitrate(LOGIC_FLAW))
    stats = service.analytics()
    assert stats["arbitrations"] == 2
    assert stats["issues_found_by_critic"].get("accuracy-critic", 0) >= 1
    assert stats["issues_found_by_critic"].get("logic-critic", 0) >= 1


def test_api_endpoints():
    client = TestClient(create_app(ArbitrationService(db_path=":memory:")))
    r = client.post("/v1/arbitrate", json={"output": FACTUAL_ERROR})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "fail" and body["confirmed_issues"]
    aid = body["arbitration_id"]
    assert client.get(f"/v1/arbitrations/{aid}").status_code == 200
    r = client.post("/v1/arbitrate/batch", json={"items": [
        {"output": GOOD_ANSWER}, {"output": LOGIC_FLAW}]})
    assert len(r.json()["results"]) == 2
    assert client.get("/v1/analytics").json()["arbitrations"] == 3
