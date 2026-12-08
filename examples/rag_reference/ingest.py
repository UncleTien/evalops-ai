"""Send the reference app's stage log to EvalOps. Reads the operator token from the environment and never prints it.

    python -m examples.rag_reference.ingest --experiment <id> --log /tmp/stages.jsonl
"""

import argparse
import json
import os
from pathlib import Path

import httpx


def records_for(log: Path, attempts: set[str]) -> list[dict]:
    rows = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    return [row for row in rows if row["attempt_id"] in attempts]


def main() -> None:  # pragma: no cover - process entry point
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    headers = {"Authorization": f"Bearer {os.environ['EVALOPS_OPERATOR_TOKEN']}"}
    with httpx.Client(base_url=args.api, headers=headers, trust_env=False) as client:
        attempts, offset = set(), 0
        while True:
            page = client.get(f"/v1/experiments/{args.experiment}/report", params={"limit": 100, "offset": offset})
            page.raise_for_status()
            cases = page.json()["cases"]
            if not cases:
                break
            attempts |= {a["attempt_id"] for case in cases for a in case["attempts"]}
            offset += len(cases)
        sent = client.post(f"/v1/experiments/{args.experiment}/stage-evidence",
                           json={"records": records_for(args.log, attempts)})
        sent.raise_for_status()
        print(sent.json())


if __name__ == "__main__":  # pragma: no cover
    main()
