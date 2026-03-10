from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.config import settings
from app.github_client import GitHubBotClient
from app.models import EvaluationRun, NormalizedEvent, PullRequestSnapshot, RiskSignal
from app.rules import evaluate, score_signals, signal_summary, top_severity
from app.storage import InMemoryStore


def parse_iso(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class GovernanceService:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store
        self.bot = GitHubBotClient(store)

    def verify_signature(self, body: bytes, signature_header: str | None) -> bool:
        if not settings.github_webhook_secret:
            return True
        if not signature_header or not signature_header.startswith("sha256="):
            return False
        sent = signature_header.split("=", 1)[1]
        digest = hmac.new(settings.github_webhook_secret.encode("utf-8"), msg=body, digestmod=hashlib.sha256).hexdigest()
        return hmac.compare_digest(digest, sent)

    def process_webhook(
        self, provider_event: str, delivery_id: str, payload: dict[str, Any]
    ) -> tuple[EvaluationRun | None, bool]:
        if self.store.seen_delivery(delivery_id):
            return None, True

        normalized = normalize_event(provider_event, delivery_id, payload)
        if normalized is None:
            return None, False

        record = self.store.append_event(normalized)
        snapshot = snapshot_from_payload(payload)
        if snapshot is not None:
            self.store.upsert_snapshot(snapshot)
            record = self.store.get_or_create_pr(snapshot.repository, snapshot.pr_number, snapshot.author)

        signals = evaluate(record, self.store)
        evaluation = EvaluationRun(
            run_id=str(uuid4()),
            repository=normalized.repository,
            pr_number=normalized.pr_number,
            score=score_signals(signals),
            top_severity=top_severity(signals),
            signals=signals,
        )
        self.store.append_evaluation(evaluation)

        comment_body = render_comment(evaluation)
        self.bot.upsert_governance_comment(normalized.repository, normalized.pr_number, comment_body)
        return evaluation, False


def snapshot_from_payload(payload: dict[str, Any]) -> PullRequestSnapshot | None:
    pr = payload.get("pull_request")
    repo = payload.get("repository", {})
    if not pr or not repo:
        return None
    return PullRequestSnapshot(
        repository=repo.get("full_name", "unknown/unknown"),
        pr_number=int(payload.get("number", pr.get("number", 0))),
        author=pr.get("user", {}).get("login", "unknown"),
        changed_files=int(pr.get("changed_files", 0)),
        additions=int(pr.get("additions", 0)),
        deletions=int(pr.get("deletions", 0)),
        commit_count=int(pr.get("commits", 0)),
        opened_at=parse_iso(pr.get("created_at")),
        updated_at=parse_iso(pr.get("updated_at") or pr.get("created_at")),
    )


def normalize_event(provider_event: str, delivery_id: str, payload: dict[str, Any]) -> NormalizedEvent | None:
    repo = payload.get("repository", {}).get("full_name", "unknown/unknown")
    pr_number = int(payload.get("number") or payload.get("pull_request", {}).get("number", 0))
    actor = payload.get("sender", {}).get("login", "unknown")

    if provider_event == "pull_request":
        action = payload.get("action")
        pr = payload.get("pull_request", {})
        actor = pr.get("user", {}).get("login", actor)
        if action == "opened":
            kind = "pr_opened"
        elif action in {"synchronize", "edited", "reopened"}:
            kind = "pr_updated"
        elif action == "closed" and pr.get("merged"):
            kind = "pr_merged"
        else:
            return None
        return NormalizedEvent(
            event_id=delivery_id,
            provider_event=provider_event,
            repository=repo,
            pr_number=pr_number,
            actor=actor,
            kind=kind,
            occurred_at=parse_iso(pr.get("updated_at") or pr.get("created_at")),
            data={"is_bot": _is_bot_login(actor)},
        )

    if provider_event == "pull_request_review":
        review = payload.get("review", {})
        state = (review.get("state") or "").lower()
        if state == "approved":
            kind = "review_approved"
        elif state == "changes_requested":
            kind = "review_changes_requested"
        else:
            kind = "review_commented"
        actor = review.get("user", {}).get("login", actor)
        return NormalizedEvent(
            event_id=delivery_id,
            provider_event=provider_event,
            repository=repo,
            pr_number=pr_number,
            actor=actor,
            kind=kind,
            occurred_at=parse_iso(review.get("submitted_at") or payload.get("pull_request", {}).get("updated_at")),
            data={"is_bot": _is_bot_login(actor)},
        )

    if provider_event == "issue_comment":
        comment = payload.get("comment", {})
        actor = comment.get("user", {}).get("login", actor)
        return NormalizedEvent(
            event_id=delivery_id,
            provider_event=provider_event,
            repository=repo,
            pr_number=pr_number,
            actor=actor,
            kind="issue_comment",
            occurred_at=parse_iso(comment.get("created_at")),
            data={"is_bot": _is_bot_login(actor)},
        )

    if provider_event == "check_run":
        check_run = payload.get("check_run", {})
        return NormalizedEvent(
            event_id=delivery_id,
            provider_event=provider_event,
            repository=repo,
            pr_number=pr_number,
            actor=actor,
            kind="ci_status",
            occurred_at=parse_iso(check_run.get("completed_at") or check_run.get("started_at")),
            data={"conclusion": check_run.get("conclusion"), "status": check_run.get("status")},
        )

    if provider_event == "check_suite":
        suite = payload.get("check_suite", {})
        return NormalizedEvent(
            event_id=delivery_id,
            provider_event=provider_event,
            repository=repo,
            pr_number=pr_number,
            actor=actor,
            kind="ci_suite_status",
            occurred_at=parse_iso(suite.get("updated_at") or suite.get("created_at")),
            data={"conclusion": suite.get("conclusion"), "status": suite.get("status")},
        )

    return None


def render_comment(evaluation: EvaluationRun) -> str:
    marker = f"<!-- governance-radar:{evaluation.repository}#{evaluation.pr_number} -->"
    grouped = {"high": [], "medium": [], "informational": []}
    for signal in evaluation.signals:
        grouped[signal.severity].append(signal)

    lines = [
        marker,
        "## PR Governance Radar",
        f"- Run ID: `{evaluation.run_id}`",
        f"- Score: `{evaluation.score}`",
        f"- Top Severity: `{evaluation.top_severity}`",
        "",
    ]
    sections = [("high", "RED: High Severity"), ("medium", "ORANGE: Medium Severity"), ("informational", "GREEN: Informational")]
    for key, label in sections:
        lines.append(f"### {label}")
        if not grouped[key]:
            lines.append("- None")
            lines.append("")
            continue
        for signal in grouped[key]:
            lines.append(f"- `{signal.name}`: {signal.details}")
            lines.append(f"  - Evidence: {', '.join(signal.evidence)}")
        lines.append("")
    lines.append("_This comment is updated in-place by bot when PR governance state changes._")
    return "\n".join(lines)


def _is_bot_login(login: str) -> bool:
    lower = login.lower()
    return lower.endswith("[bot]") or "bot" in lower
