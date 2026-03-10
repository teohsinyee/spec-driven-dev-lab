from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.service import GovernanceService
from app.storage import InMemoryStore


def _ts(base: datetime, minutes: int) -> str:
    return (base + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def _pr_payload(
    base: datetime,
    repo: str,
    pr_number: int,
    action: str,
    *,
    author: str,
    commits: int,
    additions: int,
    deletions: int,
    changed_files: int,
    minute: int,
    merged: bool = False,
) -> dict[str, Any]:
    return {
        "action": action,
        "number": pr_number,
        "repository": {"full_name": repo},
        "sender": {"login": author},
        "pull_request": {
            "number": pr_number,
            "user": {"login": author},
            "created_at": _ts(base, 0),
            "updated_at": _ts(base, minute),
            "commits": commits,
            "additions": additions,
            "deletions": deletions,
            "changed_files": changed_files,
            "merged": merged,
        },
    }


def _review_payload(base: datetime, repo: str, pr_number: int, state: str, actor: str, minute: int) -> dict[str, Any]:
    return {
        "action": "submitted",
        "number": pr_number,
        "repository": {"full_name": repo},
        "sender": {"login": actor},
        "pull_request": {"number": pr_number, "updated_at": _ts(base, minute)},
        "review": {
            "state": state,
            "submitted_at": _ts(base, minute),
            "user": {"login": actor},
        },
    }


def _comment_payload(base: datetime, repo: str, pr_number: int, actor: str, minute: int) -> dict[str, Any]:
    return {
        "number": pr_number,
        "repository": {"full_name": repo},
        "sender": {"login": actor},
        "comment": {
            "user": {"login": actor},
            "created_at": _ts(base, minute),
        },
    }


def _check_payload(base: datetime, repo: str, pr_number: int, conclusion: str, minute: int) -> dict[str, Any]:
    return {
        "number": pr_number,
        "repository": {"full_name": repo},
        "sender": {"login": "ci-bot[bot]"},
        "check_run": {
            "status": "completed",
            "conclusion": conclusion,
            "completed_at": _ts(base, minute),
        },
    }


def load_sample_data(store: InMemoryStore, service: GovernanceService) -> dict[str, object]:
    store.reset()
    base = datetime(2026, 2, 21, 10, 0, tzinfo=timezone.utc)
    delivery = 0

    def send(event: str, payload: dict[str, Any]) -> None:
        nonlocal delivery
        delivery += 1
        service.process_webhook(event, f"demo-{delivery}", payload)

    repo = "acme/payments"

    # PR 101: High severity (approval after CR, CI failure, large PR + no human review)
    send(
        "pull_request",
        _pr_payload(
            base, repo, 101, "opened", author="alex", commits=24, additions=900, deletions=180, changed_files=35, minute=1
        ),
    )
    send("check_run", _check_payload(base, repo, 101, "failure", 3))
    send("pull_request_review", _review_payload(base, repo, 101, "changes_requested", "maria", 4))
    send("pull_request_review", _review_payload(base, repo, 101, "approved", "maria", 5))

    # PR 102: Medium severity (fast approval, high commit count, high churn low comments)
    send(
        "pull_request",
        _pr_payload(
            base, repo, 102, "opened", author="jamie", commits=22, additions=420, deletions=140, changed_files=28, minute=20
        ),
    )
    send("pull_request_review", _review_payload(base, repo, 102, "approved", "nina", 21))
    send("issue_comment", _comment_payload(base, repo, 102, "nina", 23))

    # PR 103: Informational trends
    send(
        "pull_request",
        _pr_payload(
            base, repo, 103, "opened", author="alex", commits=14, additions=120, deletions=40, changed_files=10, minute=40
        ),
    )
    send("pull_request_review", _review_payload(base, repo, 103, "commented", "lee", 48))
    send("issue_comment", _comment_payload(base, repo, 103, "lee", 49))

    return {"repository": repo, "prs_loaded": 3, "events_loaded": delivery}
