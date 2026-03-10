from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from app.models import BotCommentState, EvaluationRun, InvestigationRecord, NormalizedEvent, PullRequestSnapshot


@dataclass
class PRRecord:
    snapshot: PullRequestSnapshot
    events: list[NormalizedEvent] = field(default_factory=list)
    evaluations: list[EvaluationRun] = field(default_factory=list)
    bot_comment: BotCommentState = field(default_factory=BotCommentState)


class InMemoryStore:
    def __init__(self) -> None:
        self._prs: dict[tuple[str, int], PRRecord] = {}
        self._seen_deliveries: set[str] = set()
        self._comment_id_seq = 1

    def reset(self) -> None:
        self._prs.clear()
        self._seen_deliveries.clear()
        self._comment_id_seq = 1

    def seen_delivery(self, delivery_id: str) -> bool:
        if delivery_id in self._seen_deliveries:
            return True
        self._seen_deliveries.add(delivery_id)
        return False

    def upsert_snapshot(self, snapshot: PullRequestSnapshot) -> PRRecord:
        key = (snapshot.repository, snapshot.pr_number)
        existing = self._prs.get(key)
        if existing is None:
            existing = PRRecord(snapshot=snapshot)
            self._prs[key] = existing
        else:
            existing.snapshot = snapshot
        return existing

    def get_or_create_pr(self, repository: str, pr_number: int, author: str = "unknown") -> PRRecord:
        key = (repository, pr_number)
        if key not in self._prs:
            self._prs[key] = PRRecord(
                snapshot=PullRequestSnapshot(repository=repository, pr_number=pr_number, author=author)
            )
        return self._prs[key]

    def append_event(self, event: NormalizedEvent) -> PRRecord:
        record = self.get_or_create_pr(event.repository, event.pr_number, event.actor)
        record.events.append(event)
        record.events.sort(key=lambda e: (e.occurred_at, e.event_id))
        return record

    def append_evaluation(self, evaluation: EvaluationRun) -> PRRecord:
        record = self.get_or_create_pr(evaluation.repository, evaluation.pr_number)
        record.evaluations.append(evaluation)
        return record

    def upsert_comment(self, repository: str, pr_number: int, body: str) -> BotCommentState:
        record = self.get_or_create_pr(repository, pr_number)
        if record.bot_comment.comment_id is None:
            record.bot_comment.comment_id = self._comment_id_seq
            self._comment_id_seq += 1
        record.bot_comment.body = body
        record.bot_comment.revisions.append(body)
        return record.bot_comment

    def latest_evaluation(self, repository: str, pr_number: int) -> EvaluationRun | None:
        record = self._prs.get((repository, pr_number))
        if record is None or not record.evaluations:
            return None
        return record.evaluations[-1]

    def investigation(self, repository: str, pr_number: int) -> InvestigationRecord | None:
        record = self._prs.get((repository, pr_number))
        if record is None:
            return None
        return InvestigationRecord(
            repository=repository,
            pr_number=pr_number,
            timeline=record.events,
            evaluations=record.evaluations,
            bot_comment=record.bot_comment,
        )

    def all_records(self) -> list[PRRecord]:
        return list(self._prs.values())

    def pr_summaries(self) -> list[dict[str, object]]:
        summaries: list[dict[str, object]] = []
        for record in self._prs.values():
            latest = record.evaluations[-1] if record.evaluations else None
            summaries.append(
                {
                    "repository": record.snapshot.repository,
                    "pr_number": record.snapshot.pr_number,
                    "author": record.snapshot.author,
                    "changed_lines": record.snapshot.changed_lines,
                    "commit_count": record.snapshot.commit_count,
                    "top_severity": latest.top_severity if latest else "none",
                    "score": latest.score if latest else 0,
                    "signal_count": len(latest.signals) if latest else 0,
                    "comment_id": record.bot_comment.comment_id,
                }
            )
        summaries.sort(key=lambda s: (str(s["repository"]), int(s["pr_number"])))
        return summaries

    def org_trends(self) -> dict[str, object]:
        severity_counter = Counter()
        signal_counter = Counter()
        for record in self._prs.values():
            for evaluation in record.evaluations:
                severity_counter[evaluation.top_severity] += 1
                for signal in evaluation.signals:
                    signal_counter[signal.name] += 1
        return {
            "severity_distribution": dict(severity_counter),
            "signal_distribution": dict(signal_counter),
            "pr_count": len(self._prs),
        }

    def repo_trends(self, repository: str) -> dict[str, object]:
        records = [r for r in self._prs.values() if r.snapshot.repository == repository]
        severity_counter = Counter()
        signal_counter = Counter()
        for record in records:
            for evaluation in record.evaluations:
                severity_counter[evaluation.top_severity] += 1
                for signal in evaluation.signals:
                    signal_counter[signal.name] += 1
        return {
            "repository": repository,
            "severity_distribution": dict(severity_counter),
            "signal_distribution": dict(signal_counter),
            "pr_count": len(records),
        }

    def author_cr_history(self) -> dict[str, list[bool]]:
        history: dict[str, list[bool]] = defaultdict(list)
        for record in self._prs.values():
            requested_changes = any(e.kind == "review_changes_requested" for e in record.events)
            history[record.snapshot.author].append(requested_changes)
        return history

    def reviewer_pair_approvals(self) -> dict[tuple[str, str], int]:
        pair_counts: dict[tuple[str, str], int] = defaultdict(int)
        for record in self._prs.values():
            author = record.snapshot.author
            reviewers = {e.actor for e in record.events if e.kind == "review_approved"}
            for reviewer in reviewers:
                pair_counts[(author, reviewer)] += 1
        return pair_counts

    def repo_review_depth(self, repository: str) -> list[float]:
        values: list[float] = []
        for record in self._prs.values():
            if record.snapshot.repository != repository:
                continue
            changed_files = max(record.snapshot.changed_files, 1)
            human_comments = sum(
                1
                for event in record.events
                if event.kind in {"review_commented", "issue_comment"} and not event.data.get("is_bot", False)
            )
            values.append(human_comments / changed_files)
        return values


store = InMemoryStore()
