from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean

from app.config import settings
from app.models import NormalizedEvent, PullRequestSnapshot, RiskSignal
from app.storage import InMemoryStore, PRRecord


HIGH = "high"
MEDIUM = "medium"
INFO = "informational"


WEIGHTS = {HIGH: 5, MEDIUM: 3, INFO: 1}


def _as_utc(iso_ts: str | None) -> datetime:
    if not iso_ts:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))


def _is_bot_actor(event: NormalizedEvent) -> bool:
    return bool(event.data.get("is_bot", False))


def _event_ref(event: NormalizedEvent) -> str:
    return f"{event.kind}:{event.event_id}@{event.occurred_at.isoformat()}"


def evaluate(record: PRRecord, store: InMemoryStore) -> list[RiskSignal]:
    events = list(record.events)
    snapshot = record.snapshot
    signals: list[RiskSignal] = []

    signals.extend(_high_signals(snapshot, events))
    signals.extend(_medium_signals(snapshot, events, store))
    signals.extend(_informational_signals(snapshot, events, store))

    # deterministic output order by severity then name
    severity_order = {HIGH: 0, MEDIUM: 1, INFO: 2}
    signals.sort(key=lambda s: (severity_order[s.severity], s.name, s.triggered_at))
    return signals


def score_signals(signals: list[RiskSignal]) -> int:
    return sum(WEIGHTS[s.severity] for s in signals)


def top_severity(signals: list[RiskSignal]) -> str:
    if any(s.severity == HIGH for s in signals):
        return HIGH
    if any(s.severity == MEDIUM for s in signals):
        return MEDIUM
    if signals:
        return INFO
    return "none"


def _high_signals(snapshot: PullRequestSnapshot, events: list[NormalizedEvent]) -> list[RiskSignal]:
    signals: list[RiskSignal] = []
    approvals = [e for e in events if e.kind == "review_approved"]
    crs = [e for e in events if e.kind == "review_changes_requested"]
    updates = [e for e in events if e.kind == "pr_updated"]
    merges = [e for e in events if e.kind == "pr_merged"]
    ci_events = [e for e in events if e.kind in {"ci_status", "ci_suite_status"}]

    for approval in approvals:
        prior_crs = [cr for cr in crs if cr.occurred_at <= approval.occurred_at]
        if not prior_crs:
            continue
        latest_cr = prior_crs[-1]
        newer_updates = [u for u in updates if latest_cr.occurred_at < u.occurred_at <= approval.occurred_at]
        if not newer_updates:
            signals.append(
                RiskSignal(
                    name="approval-after-cr-without-new-commit",
                    severity=HIGH,
                    triggered_at=approval.occurred_at,
                    evidence=[_event_ref(latest_cr), _event_ref(approval)],
                    details="Approval happened after requested changes without a newer commit.",
                )
            )
            break

    latest_ci = ci_events[-1] if ci_events else None
    for gate_event in approvals + merges:
        if latest_ci is None or latest_ci.data.get("conclusion") not in {"success", "neutral"}:
            ev = [_event_ref(gate_event)]
            if latest_ci is not None:
                ev.append(_event_ref(latest_ci))
            signals.append(
                RiskSignal(
                    name="ci-not-green-at-approval-or-merge",
                    severity=HIGH,
                    triggered_at=gate_event.occurred_at,
                    evidence=ev,
                    details="Approval or merge occurred while CI was not green.",
                )
            )
            break

    human_reviews = [e for e in events if e.kind.startswith("review_") and not _is_bot_actor(e)]
    if snapshot.changed_lines >= settings.large_pr_lines_threshold and len(human_reviews) == 0:
        anchor = events[-1] if events else _synthetic_event(snapshot, "snapshot")
        signals.append(
            RiskSignal(
                name="large-pr-zero-human-review",
                severity=HIGH,
                triggered_at=anchor.occurred_at,
                evidence=[f"changed_lines:{snapshot.changed_lines}", f"human_reviews:{len(human_reviews)}"],
                details="Large pull request has zero human review events.",
            )
        )

    all_reviews = [e for e in events if e.kind.startswith("review_")]
    if all_reviews and all(_is_bot_actor(r) for r in all_reviews):
        anchor = all_reviews[-1]
        signals.append(
            RiskSignal(
                name="bot-only-review",
                severity=HIGH,
                triggered_at=anchor.occurred_at,
                evidence=[_event_ref(e) for e in all_reviews],
                details="All review events are from bot accounts.",
            )
        )
    return signals


def _medium_signals(
    snapshot: PullRequestSnapshot, events: list[NormalizedEvent], store: InMemoryStore
) -> list[RiskSignal]:
    signals: list[RiskSignal] = []
    approvals = [e for e in events if e.kind == "review_approved"]
    open_or_update = [e for e in events if e.kind in {"pr_opened", "pr_updated"}]

    if approvals and open_or_update:
        latest_change = open_or_update[-1]
        earliest_approval_after = next((a for a in approvals if a.occurred_at >= latest_change.occurred_at), None)
        if earliest_approval_after and (
            earliest_approval_after.occurred_at - latest_change.occurred_at
            <= timedelta(minutes=settings.fast_approval_minutes_threshold)
        ):
            signals.append(
                RiskSignal(
                    name="suspiciously-fast-approval",
                    severity=MEDIUM,
                    triggered_at=earliest_approval_after.occurred_at,
                    evidence=[_event_ref(latest_change), _event_ref(earliest_approval_after)],
                    details="Approval arrived very quickly after latest code change.",
                )
            )

    if snapshot.commit_count >= settings.high_commit_count_threshold:
        anchor = approvals[-1] if approvals else (events[-1] if events else _synthetic_event(snapshot, "snapshot"))
        signals.append(
            RiskSignal(
                name="high-commit-count",
                severity=MEDIUM,
                triggered_at=anchor.occurred_at,
                evidence=[f"commit_count:{snapshot.commit_count}"],
                details="High commit count can indicate fragmented review surface.",
            )
        )

    pair_counts = store.reviewer_pair_approvals()
    for approval in approvals:
        author = snapshot.author
        reviewer = approval.actor
        count = pair_counts.get((author, reviewer), 0)
        if reviewer == author or count >= 3:
            signals.append(
                RiskSignal(
                    name="reviewer-author-bias-loop",
                    severity=MEDIUM,
                    triggered_at=approval.occurred_at,
                    evidence=[f"author:{author}", f"reviewer:{reviewer}", f"pair_approval_count:{count}"],
                    details="Repeated or self-review approval pattern detected.",
                )
            )
            break

    changed_files = max(snapshot.changed_files, 1)
    comment_events = [
        e for e in events if e.kind in {"review_commented", "issue_comment"} and not _is_bot_actor(e)
    ]
    density = len(comment_events) / changed_files
    if snapshot.changed_lines >= settings.churn_lines_threshold and density < settings.low_comment_density_threshold:
        anchor = events[-1] if events else _synthetic_event(snapshot, "snapshot")
        signals.append(
            RiskSignal(
                name="high-churn-low-comment-density",
                severity=MEDIUM,
                triggered_at=anchor.occurred_at,
                evidence=[f"changed_lines:{snapshot.changed_lines}", f"comment_density:{density:.3f}"],
                details="Large code churn has low discussion density.",
            )
        )

    return signals


def _informational_signals(
    snapshot: PullRequestSnapshot, events: list[NormalizedEvent], store: InMemoryStore
) -> list[RiskSignal]:
    signals: list[RiskSignal] = []

    history = store.author_cr_history().get(snapshot.author, [])
    if len(history) >= 3:
        cr_rate = sum(1 for item in history if item) / len(history)
        if cr_rate >= 0.5:
            anchor = events[-1] if events else _synthetic_event(snapshot, "snapshot")
            signals.append(
                RiskSignal(
                    name="chronic-cr-rate",
                    severity=INFO,
                    triggered_at=anchor.occurred_at,
                    evidence=[f"author:{snapshot.author}", f"cr_rate:{cr_rate:.3f}"],
                    details="Author has recurrent requested-changes history.",
                )
            )

    repo_depth_values = store.repo_review_depth(snapshot.repository)
    changed_files = max(snapshot.changed_files, 1)
    current_depth = sum(
        1
        for event in events
        if event.kind in {"review_commented", "issue_comment"} and not event.data.get("is_bot", False)
    ) / changed_files
    if repo_depth_values:
        avg_depth = mean(repo_depth_values)
        if current_depth < (avg_depth * 0.5):
            anchor = events[-1] if events else _synthetic_event(snapshot, "snapshot")
            signals.append(
                RiskSignal(
                    name="review-depth-trends",
                    severity=INFO,
                    triggered_at=anchor.occurred_at,
                    evidence=[f"current_depth:{current_depth:.3f}", f"repo_avg_depth:{avg_depth:.3f}"],
                    details="Review depth is low compared with repository trend.",
                )
            )

    lines_per_commit = snapshot.changed_lines / max(snapshot.commit_count, 1)
    if snapshot.commit_count >= 10 and lines_per_commit < 15:
        anchor = events[-1] if events else _synthetic_event(snapshot, "snapshot")
        signals.append(
            RiskSignal(
                name="commit-fragmentation-pattern",
                severity=INFO,
                triggered_at=anchor.occurred_at,
                evidence=[f"commit_count:{snapshot.commit_count}", f"lines_per_commit:{lines_per_commit:.3f}"],
                details="Many small commits can indicate fragmented development flow.",
            )
        )

    return signals


def signal_summary(signals: list[RiskSignal]) -> dict[str, int]:
    counts = Counter(signal.severity for signal in signals)
    return {"high": counts.get(HIGH, 0), "medium": counts.get(MEDIUM, 0), "informational": counts.get(INFO, 0)}


def _synthetic_event(snapshot: PullRequestSnapshot, kind: str) -> NormalizedEvent:
    return NormalizedEvent(
        event_id=f"synthetic:{snapshot.repository}:{snapshot.pr_number}:{kind}",
        provider_event="synthetic",
        repository=snapshot.repository,
        pr_number=snapshot.pr_number,
        actor="system",
        kind=kind,
        occurred_at=snapshot.updated_at,
        data={},
    )
