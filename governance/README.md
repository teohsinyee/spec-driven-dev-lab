# PR Governance Radar

Bot-first governance service for GitHub pull requests.

## Features implemented

- `POST /webhooks/github` for GitHub events with delivery deduplication.
- Deterministic 12-signal rules engine with High/Medium/Informational groups.
- Single upserted PR bot comment with structured severity sections.
- Investigation endpoint with timeline, evaluations, and comment revisions.
- Passive dashboard trend endpoints (repo and org level), no lead alerts.
- Local dashboard page at `/dashboard`.
- Sample data loader for PoC demos (`POST /api/demo/load-sample`).

## Run locally

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

## Test

```bash
pytest
```

## Run full local PoC (with sample data)

1) Start server:

```bash
uvicorn app.main:app --reload --port 8000
```

2) Load sample data:

```bash
curl -X POST http://127.0.0.1:8000/api/demo/load-sample
```

3) Open dashboard:

```text
http://127.0.0.1:8000/dashboard
```

4) Optional one-command non-server demo:

```bash
python scripts/run_poc_demo.py
```
