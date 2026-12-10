"""T11 read-only explanation of one stored Pareto report. Pure, deterministic, no model, no network, no writes.

Every statement carries citations: a JSON pointer into the stored `result` and the value found there. A statement
without a citation is never produced. Only identifiers, enumerated reasons and numbers from the report are used.
Free text that a user typed (run names) is never copied into a statement, so report text cannot act as instructions.
"""

EXPLAIN_VERSION = "explain-v1"
TOPICS = ("summary", "frontier", "excluded", "dominance")
SUPPORTED_KINDS = ("pareto",)


class ExplainError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def resolve(result: dict, pointer: str):
    """Value at an RFC 6901 pointer into the stored result. Raises KeyError when the path does not exist."""
    node = result
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        node = node[int(token)] if isinstance(node, list) else node[token]
    return node


def _cite(report_id: str, result: dict, pointer: str) -> dict:
    return {"report_id": report_id, "path": pointer, "value": resolve(result, pointer)}


def _statement(text: str, report_id: str, result: dict, pointers: list[str]) -> dict:
    return {"text": text, "citations": [_cite(report_id, result, p) for p in pointers]}


def _index_of(result: dict, run_id: str) -> int | None:
    for i, point in enumerate(result["points"]):
        if point["id"] == run_id:
            return i
    return None


def _id_pointers(result: dict) -> list[str]:
    """Pointers to run ids only (a whole list would carry user-typed names). Empty lists are cited as such."""
    pointers = [f"/points/{i}/id" for i in range(len(result["points"]))]
    pointers += [f"/excluded/{i}/id" for i in range(len(result["excluded"]))]
    return pointers or ["/points", "/excluded"]


def _summary(report_id: str, result: dict) -> list[dict]:
    statements = [
        _statement(f"The report uses method {result['method']} on the quality metric {result['quality_metric']}.",
                   report_id, result, ["/method", "/quality_metric"]),
        _statement(f"{len(result['points'])} comparable run(s) were compared and {len(result['excluded'])} were excluded.",
                   report_id, result, _id_pointers(result)),
        _statement(f"{len(result['frontier'])} run(s) are on the frontier.", report_id, result, ["/frontier"]),
    ]
    for i, limit in enumerate(result.get("limitations", [])):
        statements.append(_statement(f"Limitation recorded in the report: {limit}.", report_id, result,
                                     [f"/limitations/{i}"]))
    statements.append(_statement("The report states: a frontier for these runs only, with no overall ranking.",
                                 report_id, result, ["/claim"]))
    return statements


def _frontier(report_id: str, result: dict) -> list[dict]:
    if not result["frontier"]:
        return [_statement("No run is on the frontier because no run was comparable.", report_id, result, ["/frontier"])]
    statements = []
    for i, run_id in enumerate(result["frontier"]):
        at = _index_of(result, run_id)
        point = f"/points/{at}"
        statements.append(_statement(
            f"Run {run_id} is on the frontier: quality {result['points'][at]['quality']}, cost "
            f"{result['points'][at]['cost_micro']} micro-USD, latency P95 {result['points'][at]['latency_p95_ms']} ms.",
            report_id, result, [f"/frontier/{i}", f"{point}/quality", f"{point}/cost_micro",
                                f"{point}/latency_p95_ms"]))
    return statements


def _excluded(report_id: str, result: dict) -> list[dict]:
    if not result["excluded"]:
        return [_statement("No run was excluded.", report_id, result, ["/excluded"])]
    return [_statement(f"Run {item['id']} was excluded with the reason {item['reason']}.", report_id, result,
                       [f"/excluded/{i}/id", f"/excluded/{i}/reason"]) for i, item in enumerate(result["excluded"])]


def _dominance(report_id: str, result: dict, run_id: str | None) -> list[dict]:
    if run_id is None:
        raise ExplainError("run_id_required")
    at = _index_of(result, run_id)
    if at is None:
        raise ExplainError("run_not_in_report")
    point = result["points"][at]
    base = f"/points/{at}"
    if point["on_frontier"]:
        return [_statement(f"Run {run_id} is not dominated by any compared run.", report_id, result,
                           [f"{base}/on_frontier", f"{base}/dominated_by"])]
    statements = []
    for i, why in enumerate(point["dominance"]):
        better = ", ".join(why["better_on"])
        equal = ", ".join(why["equal_on"]) or "none"
        overlap = ("Their quality intervals overlap, so the quality difference may be sampling noise."
                   if why["quality_intervals_overlap"] else "Their quality intervals do not overlap.")
        statements.append(_statement(
            f"Run {why['by']} dominates run {run_id}: better on {better}; equal on {equal}. {overlap}",
            report_id, result, [f"{base}/dominance/{i}/by", f"{base}/dominance/{i}/better_on",
                                f"{base}/dominance/{i}/equal_on", f"{base}/dominance/{i}/quality_intervals_overlap"]))
    return statements


def explain(report_id: str, kind: str, result: dict, topic: str, run_id: str | None = None) -> dict:
    """Statements about one stored report. Raises ExplainError for an unsupported kind, topic or run."""
    if kind not in SUPPORTED_KINDS:
        raise ExplainError("explanation_not_supported")
    if topic == "summary":
        statements = _summary(report_id, result)
    elif topic == "frontier":
        statements = _frontier(report_id, result)
    elif topic == "excluded":
        statements = _excluded(report_id, result)
    elif topic == "dominance":
        statements = _dominance(report_id, result, run_id)
    else:
        raise ExplainError("unknown_topic")
    return {"version": EXPLAIN_VERSION, "report_id": report_id, "kind": kind, "topic": topic,
            "generated_by": "deterministic-template", "statements": statements}
