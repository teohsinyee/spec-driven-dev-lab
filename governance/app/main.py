from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.demo_data import load_sample_data
from app.service import GovernanceService
from app.storage import store

app = FastAPI(title="PR Governance Radar", version="0.1.0")
service = GovernanceService(store)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard_root() -> HTMLResponse:
    return dashboard()


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    html = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    return HTMLResponse(content=html)


@app.post("/webhooks/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
    x_hub_signature_256: str | None = Header(default=None),
) -> dict[str, object]:
    body = await request.body()
    if not service.verify_signature(body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="invalid signature")
    if not x_github_event or not x_github_delivery:
        raise HTTPException(status_code=400, detail="missing GitHub headers")

    payload = json.loads(body.decode("utf-8"))
    evaluation, duplicated = service.process_webhook(x_github_event, x_github_delivery, payload)
    if duplicated:
        return {"status": "duplicate"}
    if evaluation is None:
        return {"status": "ignored"}
    return {
        "status": "processed",
        "run_id": evaluation.run_id,
        "repository": evaluation.repository,
        "pr_number": evaluation.pr_number,
        "top_severity": evaluation.top_severity,
        "score": evaluation.score,
        "signal_count": len(evaluation.signals),
    }


@app.get("/api/prs/{repository:path}/{pr_number}/latest-evaluation")
def latest_evaluation(repository: str, pr_number: int) -> dict[str, object]:
    evaluation = store.latest_evaluation(repository, pr_number)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="evaluation not found")
    return evaluation.model_dump(mode="json")


@app.get("/api/prs/{repository:path}/{pr_number}/investigation")
def investigation(repository: str, pr_number: int) -> dict[str, object]:
    record = store.investigation(repository, pr_number)
    if record is None:
        raise HTTPException(status_code=404, detail="investigation not found")
    return record.model_dump(mode="json")


@app.get("/api/dashboard/repositories/{repository:path}/trends")
def repo_trends(repository: str) -> dict[str, object]:
    return store.repo_trends(repository)


@app.get("/api/dashboard/org/trends")
def org_trends() -> dict[str, object]:
    return store.org_trends()


@app.get("/api/dashboard/prs")
def dashboard_prs() -> dict[str, object]:
    return {"items": store.pr_summaries()}


@app.post("/api/demo/load-sample")
def demo_load_sample() -> dict[str, object]:
    return load_sample_data(store, service)


@app.post("/api/demo/reset")
def demo_reset() -> dict[str, str]:
    store.reset()
    return {"status": "reset"}
