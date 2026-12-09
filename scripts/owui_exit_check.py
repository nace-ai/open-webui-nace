"""Exit check against a running Open WebUI: upload each fixture, ask about it, read citations.

For each file it uploads through Open WebUI's API (which calls the adapter), waits for
processing, asks one question in a chat with only that file attached, and prints the
answer with the sources Open WebUI cites: the page it would show (`page + 1`) and
whether that source holds the expected fact.

    OWUI_URL=http://localhost:3300 OWUI_EMAIL=... OWUI_PASSWORD=... OWUI_MODEL=gpt-4.1-mini \
        uv run python scripts/owui_exit_check.py tests/fixtures
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx

CHECKS = [
    (
        "inspection-scanned.pdf",
        "Who was the chief engineer on duty during the inspection?",
        "Imogen Vasquez",
        3,
    ),
    (
        "inspection-scanned.pdf",
        "What is the repair cost estimate for the ballast tank?",
        "18,450",
        2,
    ),
    ("company.xlsx", "Which office does Talia Brenner work in?", "Lisbon", None),
    ("kestrel.pptx", "What is the approved budget for Project Kestrel?", "2.3 million", 2),
    ("sample.py", "What is MAX_ATTEMPTS set to in sample.py?", "7", None),
]


def login(client: httpx.Client, email: str, password: str) -> str:
    response = client.post("/api/v1/auths/signin", json={"email": email, "password": password})
    if response.status_code != 200:
        response = client.post(
            "/api/v1/auths/signup",
            json={"name": "Exit Check", "email": email, "password": password},
        )
    response.raise_for_status()
    return response.json()["token"]


def upload(client: httpx.Client, path: Path) -> dict:
    with path.open("rb") as handle:
        response = client.post("/api/v1/files/", files={"file": (path.name, handle)})
    response.raise_for_status()
    file = response.json()
    for _ in range(300):
        status = client.get(f"/api/v1/files/{file['id']}/process/status").json()
        if status.get("status") in ("completed", "failed"):
            file["process"] = status
            return file
        time.sleep(1)
    file["process"] = {"status": "timeout"}
    return file


def ask(client: httpx.Client, model: str, file_id: str, question: str) -> tuple[str, list]:
    body = {
        "model": model,
        "stream": True,
        "messages": [{"role": "user", "content": question}],
        "files": [{"type": "file", "id": file_id}],
    }
    answer, sources = [], []
    with client.stream("POST", "/api/chat/completions", json=body, timeout=180) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            event = json.loads(line[6:])
            sources.extend(event.get("sources") or [])
            for choice in event.get("choices") or []:
                answer.append((choice.get("delta") or {}).get("content") or "")
    return "".join(answer), sources


def cited(sources: list, fact: str) -> list[dict]:
    rows = []
    for source in sources:
        for text, metadata in zip(
            source.get("document") or [], source.get("metadata") or [], strict=False
        ):
            page = metadata.get("page")
            rows.append(
                {
                    "shown_page": page + 1 if isinstance(page, int) else None,
                    "page_label": metadata.get("page_label"),
                    "has_fact": fact in text,
                    "lane": metadata.get("ndi_lane"),
                }
            )
    return rows


def main() -> None:
    folder = Path(sys.argv[1])
    base = os.environ.get("OWUI_URL", "http://localhost:3300")
    model = os.environ.get("OWUI_MODEL", "gpt-4.1-mini")
    with httpx.Client(base_url=base, timeout=120) as client:
        token = login(client, os.environ["OWUI_EMAIL"], os.environ["OWUI_PASSWORD"])
        client.headers["Authorization"] = f"Bearer {token}"
        config = client.get("/api/v1/retrieval/config").json()
        print(
            "engine:",
            config.get("CONTENT_EXTRACTION_ENGINE"),
            "| url:",
            config.get("EXTERNAL_DOCUMENT_LOADER_URL"),
            "| key saved:",
            bool(config.get("EXTERNAL_DOCUMENT_LOADER_API_KEY")),
        )
        uploaded: dict[str, dict] = {}
        for name, question, fact, page in CHECKS:
            if name not in uploaded:
                uploaded[name] = upload(client, folder / name)
                print(f"\n== {name}: processing {uploaded[name]['process']}")
            file = uploaded[name]
            if file["process"].get("status") != "completed":
                continue
            answer, sources = ask(client, model, file["id"], question)
            rows = cited(sources, fact)
            with_fact = [row for row in rows if row["has_fact"]]
            print(f"Q: {question}\nA: {answer.strip()}")
            print(f"   answer has '{fact}': {fact in answer}")
            print(f"   expected page: {page}; sources with the fact: {with_fact}")
            print(f"   all cited: {rows}")


if __name__ == "__main__":
    main()
