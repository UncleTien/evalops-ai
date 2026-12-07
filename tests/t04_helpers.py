"""Helpers for T04: independent id derivation and a local stub that stands in for an OTLP/HTTP receiver.

The stub is NOT Langfuse. It proves our requests are well formed and our failure handling works. Nothing here
verifies behavior of an actual Langfuse environment."""

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def trace_id(experiment_id) -> str:
    return hashlib.sha256(f"evalops:trace:{experiment_id}".encode()).hexdigest()[:32]


def obs_id(kind: str, experiment_id, *key) -> str:
    return hashlib.sha256(":".join(["evalops", kind, str(experiment_id), *map(str, key)]).encode()).hexdigest()[:16]


class StubLangfuse:
    """Records requests. `script` is a list of (status, body) answered in order, then `default`."""

    def __init__(self, default=(200, {})):
        self.requests, self.script, self.default = [], [], default
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("content-length") or 0)
                body = self.rfile.read(length) if length else b""
                stub.requests.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": body})
                status, payload = stub.script.pop(0) if stub.script else stub.default
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_POST = do_GET = _answer

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def posts(self) -> list[dict]:
        return [r for r in self.requests if r["method"] == "POST"]

    def spans(self) -> list[dict]:
        return [s for r in self.posts() for rs in json.loads(r["body"])["resourceSpans"]
                for ss in rs["scopeSpans"] for s in ss["spans"]]
