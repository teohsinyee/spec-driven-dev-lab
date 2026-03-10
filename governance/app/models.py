from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class NormalizedEvent(BaseModel):
    event_id: str
    provider_event: str
    repository: str
    pr_number: int
    actor: str
    kind: str
    occurred_at: datetime
    data: dict[str, Any] = Field(default_factory=dict)


class PullRequestSnapshot(BaseModel):
    repository: str
    pr_number: int
    author: str
    changed_files: int = 0
    additions: int = 0
    deletions: int = 0
    commit_count: int = 0
    opened_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @property
    def changed_lines(self) -> int:
        return self.additions + self.deletions


class RiskSignal(BaseModel):
    name: str
    severity: str
    triggered_at: datetime
    evidence: list[str]
    details: str


class EvaluationRun(BaseModel):
    run_id: str
    repository: str
    pr_number: int
    score: int
    top_severity: str
    signals: list[RiskSignal]
    generated_at: datetime = Field(default_factory=utc_now)


class BotCommentState(BaseModel):
    comment_id: int | None = None
    body: str = ""
    revisions: list[str] = Field(default_factory=list)


class InvestigationRecord(BaseModel):
    repository: str
    pr_number: int
    timeline: list[NormalizedEvent]
    evaluations: list[EvaluationRun]
    bot_comment: BotCommentState
