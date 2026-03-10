from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def main() -> None:
    client = TestClient(app)
    loaded = client.post("/api/demo/load-sample")
    loaded.raise_for_status()
    print("Loaded:", loaded.json())

    org = client.get("/api/dashboard/org/trends")
    org.raise_for_status()
    print("Org trends:", org.json())

    prs = client.get("/api/dashboard/prs")
    prs.raise_for_status()
    items = prs.json()["items"]
    print("PR summaries:")
    for item in items:
        print(
            f"  - {item['repository']}#{item['pr_number']} "
            f"severity={item['top_severity']} score={item['score']} signals={item['signal_count']}"
        )

    if items:
        first = items[0]
        inv = client.get(f"/api/prs/{first['repository']}/{first['pr_number']}/investigation")
        inv.raise_for_status()
        inv_body = inv.json()
        print(
            "Investigation sample:",
            {
                "repository": inv_body["repository"],
                "pr_number": inv_body["pr_number"],
                "events": len(inv_body["timeline"]),
                "evaluations": len(inv_body["evaluations"]),
                "comment_id": inv_body["bot_comment"]["comment_id"],
            },
        )

    print("Dashboard URL when server is running: http://127.0.0.1:8000/dashboard")


if __name__ == "__main__":
    main()
