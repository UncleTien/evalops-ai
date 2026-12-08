"""Loopback stand-ins for an application (JSON over HTTP) and a model provider (chat completions shape).

Synthetic by construction: they answer from the authored fixture, with one deliberate wrong answer in the second
application revision and in the second model. They are never evidence about any real system.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CASES = json.loads((Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "t03_cases.json").read_text())
ANSWERS = {c["input"]: (c["expected"]["answers"][0] if c["task_type"] == "qa" else json.dumps(c["expected"]["value"]))
           for c in CASES}
FIRST_QA = next(c["input"] for c in CASES if c["task_type"] == "qa" and c.get("critical"))


def answer(text: str, regressed: bool) -> str:
    return "wrong on purpose" if regressed and text == FIRST_QA else ANSWERS.get(text, "unknown input")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith("/app/"):
            document = {"output": answer(payload["input"], self.path == "/app/v2"), "usage": {"input_tokens": 8, "output_tokens": 3}}
        else:
            model = payload["model"]
            content = answer(payload["messages"][-1]["content"], model == "fixture/model-b")
            document = {"id": "gen-fixture", "model": model, "provider": "LoopbackFixture",
                        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "cost": 0.000011}}
        data = json.dumps(document).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def start(port: int) -> ThreadingHTTPServer:
    import threading
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
