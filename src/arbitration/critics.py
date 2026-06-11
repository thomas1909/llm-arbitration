"""Three specialized critics with deliberately different blind spots.

Offline versions are deterministic heuristics; each can be swapped for a
different LLM provider behind the same `Critic` protocol — running each
dimension on a different model is the point of the architecture (shared blind
spots are the failure mode of single-model self-evaluation).
"""

from __future__ import annotations

import re
from typing import Protocol

from .schemas import Critique, Dimension, Issue


class Critic(Protocol):
    name: str
    dimension: Dimension

    def critique(self, output: str, prompt: str = "") -> Critique: ...


_EQUATION = re.compile(r"(\d+)\s*([+\-*x×])\s*(\d+)\s*=\s*(\d+)")
_PERCENT_SUM = re.compile(r"(\d{1,3})\s?%")


class AccuracyCritic:
    """Checks verifiable claims: arithmetic, percentage sums, absolute claims."""

    name = "accuracy-critic"
    dimension = Dimension.accuracy

    def critique(self, output: str, prompt: str = "") -> Critique:
        issues: list[Issue] = []
        for m in _EQUATION.finditer(output):
            a, op, b, claimed = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
            actual = a + b if op == "+" else a - b if op == "-" else a * b
            if actual != claimed:
                issues.append(Issue(
                    quote=m.group(0),
                    problem=f"erreur arithmétique : {a} {op} {b} = {actual}, pas {claimed}",
                    severity=5, verifiable=True))
        percents = [int(p) for p in _PERCENT_SUM.findall(output)]
        if ("répartition" in output.lower() or "total" in output.lower()) \
                and len(percents) >= 2 and sum(percents) not in (100,):
            issues.append(Issue(
                quote=" + ".join(f"{p}%" for p in percents),
                problem=f"les pourcentages d'une répartition somment à {sum(percents)}%, pas 100%",
                severity=4, verifiable=True))
        for absolute in ("toujours", "jamais", "100% des cas", "aucune exception"):
            if absolute in output.lower():
                issues.append(Issue(
                    quote=absolute,
                    problem="affirmation absolue rarement vérifiable",
                    severity=2, verifiable=False))
        score = 5 - min(4, sum(i.severity >= 4 for i in issues) * 2 + sum(
            i.severity < 4 for i in issues))
        return Critique(dimension=self.dimension, critic_name=self.name,
                        score=max(1, score), issues=issues,
                        self_confidence=0.9 if any(i.verifiable for i in issues) else 0.7)


class LogicCritic:
    """Checks that conclusions are supported: contradictions, circularity,
    'donc' without premises."""

    name = "logic-critic"
    dimension = Dimension.logic

    def critique(self, output: str, prompt: str = "") -> Critique:
        issues: list[Issue] = []
        text = output.lower()
        affirmed = set(re.findall(r"\best ([a-zà-ÿ]+)\b", text))
        negated = set(re.findall(r"\bn'est pas ([a-zà-ÿ]+)\b", text))
        for word in sorted(affirmed & negated):
            issues.append(Issue(
                quote=f"est {word} / n'est pas {word}",
                problem=f"contradiction interne sur « {word} »",
                severity=5, verifiable=True))
        for m in re.finditer(r"([^.]{10,80})\bdonc\b([^.]{10,80})", text):
            premise, conclusion = m.group(1).strip(), m.group(2).strip()
            p_tokens = set(premise.split())
            c_tokens = set(conclusion.split())
            if len(c_tokens) > 2 and len(p_tokens & c_tokens) / len(c_tokens) > 0.7:
                issues.append(Issue(
                    quote=m.group(0)[:90],
                    problem="raisonnement circulaire : la conclusion répète la prémisse",
                    severity=4, verifiable=False))
        if re.search(r"^\s*donc\b", text) and not re.search(
                r"\b(car|parce que|puisque|étant donné)\b", text):
            issues.append(Issue(
                quote="donc (en ouverture)",
                problem="conclusion sans prémisse explicite",
                severity=3, verifiable=False))
        score = 5 - min(4, sum(i.severity >= 4 for i in issues) * 2
                        + sum(i.severity < 4 for i in issues))
        return Critique(dimension=self.dimension, critic_name=self.name,
                        score=max(1, score), issues=issues, self_confidence=0.75)


_STOPWORDS = {
    "quels", "quelles", "quel", "quelle", "sont", "pour", "dans", "avec",
    "cette", "leurs", "elles", "vous", "nous", "être", "avoir", "plus",
    "what", "which", "with", "this", "that", "your", "have",
}


class CompletenessCritic:
    """Checks that every part of the question is addressed."""

    name = "completeness-critic"
    dimension = Dimension.completeness

    @staticmethod
    def _parts(prompt: str) -> list[str]:
        parts = [p.strip() for p in re.split(r"[?;]|(?:\bet\b(?=[^.]*\?))", prompt)
                 if p and len(p.strip()) > 12]
        return parts

    @staticmethod
    def _content_tokens(text: str) -> set[str]:
        return {t for t in re.findall(r"[\wà-ÿ]{4,}", text.lower())
                if t not in _STOPWORDS}

    def critique(self, output: str, prompt: str = "") -> Critique:
        issues: list[Issue] = []
        out_tokens = self._content_tokens(output)
        for part in self._parts(prompt):
            part_tokens = self._content_tokens(part)
            if not part_tokens:
                continue
            recall = len(part_tokens & out_tokens) / len(part_tokens)
            if recall < 0.25:
                issues.append(Issue(
                    quote=part[:80],
                    problem="cette partie de la question n'est pas traitée dans la réponse",
                    severity=4, verifiable=False))
        score = 5 - min(4, 2 * len(issues))
        return Critique(dimension=self.dimension, critic_name=self.name,
                        score=max(1, score), issues=issues, self_confidence=0.7)


def default_critics() -> list[Critic]:
    return [AccuracyCritic(), LogicCritic(), CompletenessCritic()]
