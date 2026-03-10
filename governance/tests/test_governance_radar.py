from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.storage import store


client = TestClient(app)


def _ts(minutes: int) -> str:
    base = datetime(2026, 2, 21, 0, 0, tzinfo=timezone.utc)
    return (base + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def _pr_payload(action: str, *, commits: int = 1, additions: int = 10, deletions: int = 5, changed_files: int = 2) -> dict:
    return {
        "action": action,
        "number": 42,
        "repository": {"full_name": "acme/repo"},
        "sender": {"login": "author"},
        "pull_request": {
            "number": 42,
            "user": {"login": "author"},
            "created_at": _ts(0),
            "updated_at": _ts(1 if action == "opened" else 2),
            "commits": commits,
            "additions": additions,
            "deletions": deletions,
            "changed_files": changed_files,
            "merged": action == "closed",
        },
    }


def _review_payload(state: str, *, actor: str, minute: int) -> dict:
    return {
        "action": "submitted",
        "number": 42,
        "repository": {"full_name": "acme/repo"},
        "sender": {"login": actor},
        "pull_request": {"number": 42, "updated_at": _ts(minute)},
        "review": {
            "state": state,
            "submitted_at": _ts(minute),
            "user": {"login": actor},
        },
    }


def _check_run_payload(conclusion: str, *, minute: int) -> dict:
    return {
        "repository": {"full_name": "acme/repo"},
        "number": 42,
        "sender": {"login": "ci-bot[bot]"},
        "check_run": {
            "status": "completed",
            "conclusion": conclusion,
            "completed_at": _ts(minute),
        },
    }


def _post(event: str, delivery: str, payload: dict) -> dict:
    response = client.post(
        "/webhooks/github",
        headers={"x-github-event": event, "x-github-delivery": delivery},
        json=payload,
    )
    assert response.status_code == 200
    return response.json()


def setup_function() -> None:
    store.reset()


def test_high_rule_ci_not_green_triggers_comment_and_investigation() -> None:
    _post("pull_request", "d1", _pr_payload("opened"))
    _post("check_run", "d2", _check_run_payload("failure", minute=2))
    _post("pull_request_review", "d3", _review_payload("approved", actor="reviewer1", minute=3))

    latest = client.get("/api/prs/acme/repo/42/latest-evaluation")
    assert latest.status_code == 200
    body = latest.json()
    signal_names = {signal["name"] for signal in body["signals"]}
    assert "ci-not-green-at-approval-or-merge" in signal_names

    investigation = client.get("/api/prs/acme/repo/42/investigation")
    assert investigation.status_code == 200
    inv_body = investigation.json()
    assert inv_body["bot_comment"]["comment_id"] == 1
    assert "RED: High Severity" in inv_body["bot_comment"]["body"]


def test_medium_or_info_still_generates_comment_sections() -> None:
    _post("pull_request", "d1", _pr_payload("opened", commits=22, additions=50, deletions=20, changed_files=20))
    _post("pull_request_review", "d2", _review_payload("commented", actor="human-reviewer", minute=15))

    inv = client.get("/api/prs/acme/repo/42/investigation")
    assert inv.status_code == 200
    body = inv.json()["bot_comment"]["body"]
    assert "ORANGE: Medium Severity" in body
    assert "GREEN: Informational" in body


def test_re_evaluation_updates_same_comment_no_duplicate() -> None:
    _post("pull_request", "d1", _pr_payload("opened"))
    _post("pull_request_review", "d2", _review_payload("approved", actor="reviewer1", minute=3))
    _post("pull_request", "d3", _pr_payload("synchronize"))

    inv = client.get("/api/prs/acme/repo/42/investigation")
    assert inv.status_code == 200
    comment_state = inv.json()["bot_comment"]
    assert comment_state["comment_id"] == 1
    assert len(comment_state["revisions"]) == 3


def test_duplicate_delivery_is_ignored_deterministically() -> None:
    _post("pull_request", "d1", _pr_payload("opened"))
    duplicate = _post("pull_request", "d1", _pr_payload("opened"))
    assert duplicate["status"] == "duplicate"


def test_dashboard_trends_exposed_without_alert_channels() -> None:
    _post("pull_request", "d1", _pr_payload("opened", commits=30, additions=800, deletions=100, changed_files=50))
    org = client.get("/api/dashboard/org/trends")
    assert org.status_code == 200
    org_body = org.json()
    assert "severity_distribution" in org_body
    assert org_body["pr_count"] >= 1

    repo = client.get("/api/dashboard/repositories/acme/repo/trends")
    assert repo.status_code == 200
    assert repo.json()["repository"] == "acme/repo"


def test_demo_loader_and_dashboard_page() -> None:
    loaded = client.post("/api/demo/load-sample")
    assert loaded.status_code == 200
    body = loaded.json()
    assert body["prs_loaded"] == 3
    assert body["events_loaded"] >= 10

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "PR Governance Radar PoC" in dash.text

    prs = client.get("/api/dashboard/prs")
    assert prs.status_code == 200
    assert len(prs.json()["items"]) == 3
