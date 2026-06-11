"""The adjudicator: weighs critic evidence, resolves disagreements, and
produces the final confidence-scored verdict with actionable callouts."""

from __future__ import annotations

import uuid

from .schemas import (
    AdjudicatedIssue,
    Critique,
    Disagreement,
    Verdict,
    VerdictStatus,
)


def adjudicate(
    critiques: list[Critique],
    disagreements: list[Disagreement],
    arbitration_id: str | None = None,
) -> Verdict:
    arbitration_id = arbitration_id or uuid.uuid4().hex[:12]
    active = [c for c in critiques if not c.failed]
    degraded = any(c.failed for c in critiques)

    confirmed: list[AdjudicatedIssue] = []
    dismissed: list[AdjudicatedIssue] = []
    for critique in active:
        peers_found_issues = any(
            other.issues for other in active if other is not critique)
        for issue in critique.issues:
            # Evidence-based resolution: mechanical evidence is always
            # confirmed; severe issues from a confident critic are confirmed;
            # mild, unverifiable, uncorroborated flags are dismissed.
            if issue.verifiable:
                confirmed.append(AdjudicatedIssue(
                    issue=issue, raised_by=critique.critic_name, confirmed=True,
                    reasoning="preuve mécanique vérifiable (calcul/contradiction)."))
            elif issue.severity >= 4 and critique.self_confidence >= 0.7:
                confirmed.append(AdjudicatedIssue(
                    issue=issue, raised_by=critique.critic_name, confirmed=True,
                    reasoning="sévérité élevée signalée par un critique confiant."))
            elif issue.severity <= 2 and not peers_found_issues:
                dismissed.append(AdjudicatedIssue(
                    issue=issue, raised_by=critique.critic_name, confirmed=False,
                    reasoning="signal mineur non corroboré par les autres critiques."))
            else:
                confirmed.append(AdjudicatedIssue(
                    issue=issue, raised_by=critique.critic_name, confirmed=True,
                    reasoning="signal corroboré par le contexte des autres critiques."))

    if active:
        base = round(sum(c.score for c in active) / len(active) * 2)
    else:
        base = 5
    penalty = sum(2 if a.issue.severity >= 4 else 1 for a in confirmed)
    overall = max(1, min(10, base - penalty))

    severe = [a for a in confirmed if a.issue.severity >= 4]
    if not confirmed:
        status = VerdictStatus.passed
    elif severe:
        status = VerdictStatus.failed
    else:
        status = VerdictStatus.flagged

    confidence = (sum(c.self_confidence for c in active) / len(active)) if active else 0.0
    if degraded:
        confidence = round(confidence * 0.7, 3)
    if disagreements:
        confidence = round(confidence * 0.9, 3)

    parts = [f"{len(confirmed)} problème(s) confirmé(s)",
             f"{len(dismissed)} signal(aux) écarté(s)"]
    if degraded:
        parts.append("verdict dégradé : un critique était indisponible")
    if disagreements:
        parts.append(f"{len(disagreements)} désaccord(s) entre critiques arbitré(s)")
    summary = (
        f"Score {overall}/10 ({status.value}). " + " ; ".join(parts) + "."
    )

    return Verdict(
        arbitration_id=arbitration_id,
        status=status,
        overall_score=overall,
        confidence=round(confidence, 3),
        confirmed_issues=confirmed,
        dismissed_flags=dismissed,
        disagreements=disagreements,
        critiques=critiques,
        summary=summary,
        degraded=degraded,
    )
