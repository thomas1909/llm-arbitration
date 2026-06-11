"""Parallel critic dispatch (fan-out/fan-in) with graceful degradation,
disagreement detection, and short-circuit on unanimous approval."""

from __future__ import annotations

import asyncio

from .critics import Critic
from .schemas import Critique, Disagreement


async def _run_critic(critic: Critic, output: str, prompt: str) -> Critique:
    try:
        return await asyncio.to_thread(critic.critique, output, prompt)
    except Exception:  # graceful degradation: the verdict survives
        return Critique(
            dimension=critic.dimension, critic_name=critic.name,
            score=3, issues=[], self_confidence=0.0, failed=True)


async def dispatch(critics: list[Critic], output: str, prompt: str = "") -> list[Critique]:
    return list(await asyncio.gather(
        *(_run_critic(c, output, prompt) for c in critics)))


def detect_disagreements(critiques: list[Critique]) -> list[Disagreement]:
    active = [c for c in critiques if not c.failed]
    disagreements: list[Disagreement] = []

    scores = {c.dimension: c.score for c in active}
    if scores and max(scores.values()) - min(scores.values()) >= 3:
        low = min(scores, key=lambda d: scores[d])
        high = max(scores, key=lambda d: scores[d])
        disagreements.append(Disagreement(
            description=(f"écart de score important : {low.value}={scores[low]} "
                         f"vs {high.value}={scores[high]}"),
            dimensions=[low, high]))

    finders = [c for c in active if c.issues]
    silent = [c for c in active if not c.issues]
    if finders and silent and any(
            i.severity >= 4 for c in finders for i in c.issues):
        disagreements.append(Disagreement(
            description=(f"{', '.join(c.critic_name for c in finders)} signale(nt) des "
                         f"problèmes sévères que "
                         f"{', '.join(c.critic_name for c in silent)} n'a/ont pas vus"),
            dimensions=[c.dimension for c in finders]))
    return disagreements


def unanimous_pass(critiques: list[Critique]) -> bool:
    active = [c for c in critiques if not c.failed]
    return bool(active) and all(c.score == 5 and not c.issues for c in active)
