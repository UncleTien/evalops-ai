"""Thin static HTML view of a gate report. Every value is escaped. The same dict feeds the JSON output, so the two
cannot disagree. Trace links arrive with T04 and are shown as unavailable."""

from html import escape


def _cell(value) -> str:
    return "<td>" + escape("" if value is None else str(value)) + "</td>"


def _evidence_label(candidate: dict) -> str:
    name = candidate.get("evidence_class", "unknown")
    if name == "http-fixture-synthetic":
        return "http-fixture-synthetic: controlled HTTP workflow evidence"
    return name + (": workflow evidence, not model quality" if name == "mock-simulated" else "")


def _trace_line(info: dict | None) -> str:
    if not info:
        return "not reported"
    local = info["local_evidence"]
    export = info["export"]
    link = ((info["langfuse_url"] + (" (verified by read-back)" if info["langfuse_url_verified"] else " (unverified: not read back)"))
            if info["langfuse_url"] else "no Langfuse link (not connected, not fully delivered)")
    state = ", ".join(f"{k}={v}" for k, v in sorted(export["by_status"].items())) or "no export attempted"
    return (f"trace {info['trace_id']} {info['availability']}, {local['observations']} local observations, export "
            f"{'configured' if export['configured'] else 'not configured'} ({state}), {link}")


def render(report: dict) -> str:
    verdict = report.get("verdict") or "REJECTED"
    rows = []
    for rule in report.get("rules", []):
        rows.append("<tr>" + "".join(_cell(v) for v in (
            rule["rule_id"], rule["type"], rule["metric"], rule["status"], rule["reason_code"],
            rule["expected"], rule["actual"])) + "</tr>")
    cases = []
    for name, data in ((report.get("comparison") or {}).get("metrics") or {}).items():
        if not data.get("comparable"):
            cases.append("<tr>" + "".join(_cell(v) for v in (name, "", "not run in candidate", "", "", "")) + "</tr>")
            continue
        for pair in data["pairs"]:
            cases.append("<tr>" + "".join(_cell(v) for v in (
                name, pair["case_id"], pair["classification"], "yes" if pair["critical"] else "no",
                pair.get("baseline_status"), pair.get("candidate_status"))) + "</tr>")
    metrics = []
    for name, data in ((report.get("comparison") or {}).get("metrics") or {}).items():
        if data.get("comparable"):
            metrics.append("<tr>" + "".join(_cell(v) for v in (
                name, data["baseline"]["coverage"], data["candidate"]["coverage"], data["baseline"]["quality_pass_rate"],
                data["candidate"]["quality_pass_rate"], data["counts"]["regressed"], data["counts"]["recovered"])) + "</tr>")
    baseline = report.get("baseline") or {}
    candidate = report.get("candidate") or {}
    head = "".join(f"<li>{escape(k)}: <b>{escape(str(v))}</b></li>" for k, v in (
        ("verdict", verdict), ("exit code", report.get("exit_code")), ("release eligible", report.get("release_eligible")),
        ("release blockers", ", ".join(report.get("release_blockers", []))),
        ("policy", f"{report.get('policy', {}).get('policy_key')} v{report.get('policy', {}).get('version')} "
                   f"({report.get('policy', {}).get('kind')})"),
        ("policy checksum", report.get("policy_checksum")), ("baseline approval", baseline.get("approval_id")),
        ("baseline purpose", baseline.get("purpose")), ("baseline actor", baseline.get("actor")),
        ("candidate experiment", candidate.get("experiment_id")), ("reasons", ", ".join(report.get("reasons", []))),
        ("trace (candidate)", _trace_line((report.get("telemetry") or {}).get("candidate"))),
        ("trace (baseline)", _trace_line((report.get("telemetry") or {}).get("baseline"))), ("evidence class", _evidence_label(candidate))))
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>EvalOps gate report</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:2rem}table{border-collapse:collapse;margin:1rem 0}"
        "td,th{border:1px solid #888;padding:.25rem .5rem;text-align:left}</style></head><body>"
        f"<h1>Gate verdict: {escape(verdict)}</h1><ul>{head}</ul>"
        "<h2>Rules</h2><table><tr><th>rule</th><th>type</th><th>metric</th><th>status</th><th>reason</th>"
        "<th>expected</th><th>actual</th></tr>" + "".join(rows) + "</table>"
        "<h2>Metrics</h2><table><tr><th>metric</th><th>baseline coverage</th><th>candidate coverage</th>"
        "<th>baseline pass rate</th><th>candidate pass rate</th><th>regressed</th><th>recovered</th></tr>"
        + "".join(metrics) + "</table><h2>Cases</h2><table><tr><th>metric</th><th>case</th><th>change</th>"
        "<th>critical</th><th>baseline</th><th>candidate</th></tr>" + "".join(cases) + "</table></body></html>"
    )
