"""A tiny original RAG application with injected faults, used to exercise T09 diagnosis. No model, no network egress.

It speaks the EvalOps HTTP target contract (`{"input": ...}` to `{"output": ...}`) and writes its own stage records,
keyed by the Idempotency-Key header, which EvalOps sets to the attempt id. The records describe what this synthetic
pipeline did. They are not evidence about any real application or model.

    python -m examples.rag_reference.app --port 8901 --log /tmp/stages.jsonl [--healthy]
"""

import argparse
import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
CORPUS = {doc["topic"]: doc for doc in json.loads((HERE / "corpus.json").read_text())}
QUESTIONS = json.loads((HERE / "answers.json").read_text())


def answer(question: str, *, healthy: bool) -> tuple[str, list[tuple[str, str]]]:
    """Returns the output and the (stage, status) records the pipeline reports."""
    known = QUESTIONS.get(question)
    if known is None:
        return "unknown", [("retrieval", "empty"), ("context", "empty"), ("generation", "ok"), ("parser", "ok")]
    fault = None if healthy else known["fault"]
    stages: list[tuple[str, str]] = []
    found = None if fault == "retrieval" else CORPUS[known["topic"]]
    stages.append(("retrieval", "ok" if found else "empty"))
    context = None if fault == "context" else found
    stages.append(("context", "ok" if context else "dropped_evidence" if found else "empty"))
    output = known["answer"] if context else "unknown"
    if fault in ("generation", "unlogged-context", "contradictory-log"):
        output = "something else"
    stages.append(("generation", "ok"))
    if fault == "tool":
        output = "unavailable"
        stages.append(("tool", "error"))
    if fault == "parser":
        output = "{unparsed"
    stages.append(("parser", "error" if fault == "parser" else "ok"))
    if fault == "unlogged-context":
        stages = [s for s in stages if s[0] != "context"]
    if fault == "contradictory-log":
        stages.append(("retrieval", "empty"))
    return output, stages


class ReferenceApp(ThreadingHTTPServer):
    def __init__(self, port: int = 0, *, healthy: bool = False, log: Path | None = None, revision: str = "1"):
        self.healthy, self.log, self.records = healthy, log, []
        self.identity = f"rag-reference@{revision}"
        super().__init__(("127.0.0.1", port), Handler)

    def record(self, attempt_id: str, stages: list[tuple[str, str]]) -> None:
        now = datetime.now(UTC).isoformat()
        rows = [{"attempt_id": attempt_id, "app_identity": self.identity, "trace_id": attempt_id.replace("-", ""),
                 "stage": stage, "status": status, "evidence_pointer": f"rag:{attempt_id}#{stage}:{status}",
                 "observed_at": now} for stage, status in stages]
        self.records.extend(rows)
        if self.log:
            with self.log.open("a") as stream:
                stream.writelines(json.dumps(row) + "\n" for row in rows)


class Handler(BaseHTTPRequestHandler):
    server: ReferenceApp

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            question = json.loads(self.rfile.read(min(length, 65_536)))["input"]
            if not isinstance(question, str):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "bad_request"})
        output, stages = answer(question, healthy=self.server.healthy)
        attempt_id = self.headers.get("Idempotency-Key")
        if attempt_id:
            self.server.record(attempt_id, stages)
        self.reply(200, {"output": output, "usage": {"input_tokens": 8, "output_tokens": 4}})

    def reply(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main() -> None:  # pragma: no cover - process entry point
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8901)
    parser.add_argument("--log", type=Path, default=None)
    parser.add_argument("--healthy", action="store_true", help="turn the injected faults off")
    parser.add_argument("--revision", default="1")
    args = parser.parse_args()
    app = ReferenceApp(args.port, healthy=args.healthy, log=args.log, revision=args.revision)
    print(f"{app.identity} on http://127.0.0.1:{app.server_port}/answer")
    app.serve_forever()


if __name__ == "__main__":  # pragma: no cover
    main()
