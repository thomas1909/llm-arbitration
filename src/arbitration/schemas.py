"""Structured critique format shared by every critic and the adjudicator."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Dimension(str, Enum):
    accuracy = "accuracy"
    logic = "logic"
    completeness = "completeness"


class Issue(BaseModel):
    quote: str                      # excerpt from the evaluated output
    problem: str                    # what is wrong with it
    severity: int = Field(ge=1, le=5)
    verifiable: bool = False        # backed by mechanical evidence (math, etc.)


class Critique(BaseModel):
    dimension: Dimension
    critic_name: str
    score: int = Field(ge=1, le=5)          # 5 = flawless on this dimension
    issues: list[Issue] = Field(default_factory=list)
    self_confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    failed: bool = False                    # critic crashed / unavailable


class Disagreement(BaseModel):
    description: str
    dimensions: list[Dimension]


class AdjudicatedIssue(BaseModel):
    issue: Issue
    raised_by: str
    confirmed: bool
    reasoning: str


class VerdictStatus(str, Enum):
    passed = "pass"
    flagged = "flagged"
    failed = "fail"


class Verdict(BaseModel):
    arbitration_id: str
    status: VerdictStatus
    overall_score: int = Field(ge=1, le=10)
    confidence: float = Field(ge=0.0, le=1.0)
    confirmed_issues: list[AdjudicatedIssue] = Field(default_factory=list)
    dismissed_flags: list[AdjudicatedIssue] = Field(default_factory=list)
    disagreements: list[Disagreement] = Field(default_factory=list)
    critiques: list[Critique] = Field(default_factory=list)
    summary: str = ""
    degraded: bool = False          # at least one critic was unavailable
