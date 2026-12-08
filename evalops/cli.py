"""Command line interface over the same domain functions as the API.

Exit codes: 0 PASS, 10 FAIL, 20 INCONCLUSIVE, 30 invalid configuration, rejected comparison or system error.
Only exit 0 is a successful release gate. All output is JSON on stdout. Errors are JSON with a `code`.
"""

import argparse
import json
import sys
import time
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from evalops import release as rel
from evalops import telemetry_export
from evalops.database import Settings, add_version
from evalops.datasets import DatasetImport, prepare_import
from evalops.experiments import DomainError, ExperimentRequest, create_experiment
from evalops.experiments import report as experiment_report
from evalops.gates import EXIT_ERROR, GatePolicy
from evalops.report_html import render
from evalops.worker import Worker


class CliError(Exception):
    def __init__(self, code: str, detail: str | None = None):
        self.code, self.detail = code, detail


def _read_json(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        raise CliError("unreadable_json_file", path) from None


def _sessions() -> sessionmaker:
    try:
        url = Settings.from_env().database_url
    except ValueError:
        raise CliError("invalid_environment", "EVALOPS_DATABASE_URL and EVALOPS_OPERATOR_TOKEN must be set") from None
    return sessionmaker(create_engine(url, hide_parameters=True, pool_pre_ping=True))


def _emit(data: dict, out: str | None = None) -> None:
    text = json.dumps(data, indent=2, default=str, sort_keys=True)
    if out:
        Path(out).write_text(text + "\n")
    print(text)


def cmd_dataset_load(args, sessions) -> int:
    """Import a JSON case file as a new draft version and freeze it. Fixture setup for local runs and CI."""
    try:
        body = DatasetImport(dataset_key=args.key, title=args.title, format="json", mode="commit",
                             content=Path(args.file).read_text())
    except (OSError, ValidationError):
        raise CliError("invalid_dataset_file", args.file) from None
    prepared = prepare_import(body)
    if prepared.errors:
        raise CliError("dataset_invalid", ",".join(sorted({e.code for e in prepared.errors})))
    with sessions() as session, session.begin():
        row = add_version(session, args.key, prepared)
        row.state, row.frozen_at = "FROZEN", func.now()
        session.flush()
        _emit({"dataset_version_id": row.id, "dataset_key": row.dataset_key, "version": row.version, "checksum": row.checksum})
    return 0


def cmd_policy_register(args, sessions) -> int:
    try:
        policy = GatePolicy.model_validate(_read_json(args.file))
    except ValidationError as error:
        raise CliError("invalid_policy", f"{error.error_count()} validation errors") from None
    with sessions() as session, session.begin():
        row, created = rel.register_policy(session, policy)
        _emit({"policy_key": row.policy_key, "version": row.version, "checksum": row.checksum, "kind": row.kind,
               "created": created})
    return 0


def cmd_experiment_run(args, sessions) -> int:
    """Create an experiment and run one in-process worker until it is terminal."""
    try:
        request = ExperimentRequest.model_validate(_read_json(args.request))
    except ValidationError as error:
        raise CliError("invalid_experiment_request", f"{error.error_count()} validation errors") from None
    with sessions() as session, session.begin():
        experiment, _ = create_experiment(session, request, args.key)
        experiment_id = experiment.id
    worker = Worker(sessions, worker_id="cli-inline")
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        claim = worker.claim(only=experiment_id)
        if claim is not None:
            worker.run_claim(claim)
        with sessions() as session:
            report = experiment_report(session, experiment_id, limit=1)
        if report["job"]["state"] not in ("QUEUED", "RUNNING", "CANCEL_REQUESTED"):
            break
        time.sleep(0.2)
    else:
        raise CliError("experiment_timeout", str(experiment_id))
    _emit({"experiment_id": experiment_id, "state": report["job"]["state"], "completion": report["job"]["completion"],
           "manifest_checksum": report["manifest_checksum"], "budget": {
               k: report["budget"][k] for k in ("simulated_spent_micro", "held_unknown_micro", "actual_billed_micro")}}, args.output)
    return 40 if report["job"]["state"] == "PAUSED" else 0  # 40: stopped at a checkpoint, not finished


def cmd_telemetry_show(args, sessions) -> int:
    with sessions() as session:
        _emit(telemetry_export.summary(session, UUID(args.experiment)))
    return 0


def cmd_telemetry_export(args, sessions) -> int:
    try:
        config = telemetry_export.load_config()
    except telemetry_export.ConfigError as error:
        raise CliError(error.code) from None
    if config is None:
        raise CliError("telemetry_not_configured", "set EVALOPS_LANGFUSE_* after approving the environment and data policy")
    sink = telemetry_export.OtlpJsonSink(config)
    experiment = UUID(args.experiment)
    if args.preflight:
        plan = telemetry_export.preflight(sessions, experiment, config)
        _emit(plan)
        return 30 if plan["violations"] else 0
    result = telemetry_export.export_pending(sessions, experiment, sink, config, requeue_failed=args.requeue_failed)
    if args.confirm:
        result["read_back"] = telemetry_export.confirm(sessions, experiment, sink, config)
    with sessions() as session:
        _emit({"result": result, **telemetry_export.summary(session, experiment)})
    with sessions() as session:
        export = telemetry_export.summary(session, experiment)["export"]
    # exit 0 only when every closed observation was delivered (and read back when asked). An outage is never success.
    ok = export["all_delivered"] and not result.get("refused") and (not args.confirm or export["overall"] == "CONFIRMED")
    return 0 if ok else 30


def cmd_baseline_approve(args, sessions) -> int:
    request = rel.ApprovalRequest(
        scope_key=args.scope, experiment_id=UUID(args.experiment), actor=args.actor, reason=args.reason,
        purpose=args.purpose, confirm=args.confirm,
        expected_predecessor_id=UUID(args.expected_predecessor) if args.expected_predecessor else None)
    with sessions() as session, session.begin():
        row = rel.approve_baseline(session, request)
        _emit(rel.approval_view(session, row))
    return 0


def cmd_gate_evaluate(args, sessions) -> int:
    try:
        with sessions() as session, session.begin():
            report, _ = rel.evaluate_candidate(
                session, scope_key=args.scope, approval_id=None, candidate_id=UUID(args.candidate),
                policy_key=args.policy_key, policy_version=args.policy_version)
    except rel.IncompatibleComparison as error:
        raise CliError("incompatible_comparison", ",".join(error.report["compatibility"]["failed_checks"])) from None
    _emit(report, args.json_out)
    if args.html_out:
        Path(args.html_out).write_text(render(report))
    return report["exit_code"]


def cmd_gate_replay(args, sessions) -> int:
    with sessions() as session:
        result = rel.replay(session, UUID(args.report))
    _emit(result)
    return 0 if result["identical"] and result["candidate_evidence_unchanged"] and result["baseline_evidence_intact"] else EXIT_ERROR


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalops", description=__doc__)
    sub = parser.add_subparsers(dest="group", required=True)
    dataset = sub.add_parser("dataset").add_subparsers(dest="action", required=True)
    p = dataset.add_parser("load")
    p.add_argument("--file", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--title", default="Fixture dataset")
    p.set_defaults(func=cmd_dataset_load)
    policy = sub.add_parser("policy").add_subparsers(dest="action", required=True)
    p = policy.add_parser("register")
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_policy_register)
    experiment = sub.add_parser("experiment").add_subparsers(dest="action", required=True)
    p = experiment.add_parser("run")
    p.add_argument("--request", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--output")
    p.add_argument("--timeout", type=int, default=300)
    p.set_defaults(func=cmd_experiment_run)
    telemetry = sub.add_parser("telemetry").add_subparsers(dest="action", required=True)
    p = telemetry.add_parser("show")
    p.add_argument("--experiment", required=True)
    p.set_defaults(func=cmd_telemetry_show)
    p = telemetry.add_parser("export")
    p.add_argument("--experiment", required=True)
    p.add_argument("--requeue-failed", action="store_true")
    p.add_argument("--confirm", action="store_true", help="read the trace back and mark matching spans CONFIRMED")
    p.add_argument("--preflight", action="store_true", help="show destination, counts and payload policy check, send nothing")
    p.set_defaults(func=cmd_telemetry_export)
    baseline = sub.add_parser("baseline").add_subparsers(dest="action", required=True)
    p = baseline.add_parser("approve")
    p.add_argument("--scope", required=True)
    p.add_argument("--experiment", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--purpose", required=True, choices=["release-baseline", "test-fixture-setup"])
    p.add_argument("--expected-predecessor")
    p.add_argument("--confirm", required=True, help=f"must be exactly {rel.CONFIRMATION}")
    p.set_defaults(func=cmd_baseline_approve)
    gate = sub.add_parser("gate").add_subparsers(dest="action", required=True)
    p = gate.add_parser("evaluate")
    p.add_argument("--scope", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--policy-key", required=True)
    p.add_argument("--policy-version", type=int, required=True)
    p.add_argument("--json-out")
    p.add_argument("--html-out")
    p.set_defaults(func=cmd_gate_evaluate)
    p = gate.add_parser("replay")
    p.add_argument("--report", required=True)
    p.set_defaults(func=cmd_gate_replay)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exit_:  # argparse usage errors are invocation errors
        return EXIT_ERROR if exit_.code else 0
    try:
        return args.func(args, _sessions())
    except CliError as error:
        _emit({"error": {"code": error.code, "detail": error.detail}})
    except DomainError as error:
        _emit({"error": {"code": error.code}})
    except (ValueError, ValidationError):
        _emit({"error": {"code": "invalid_argument"}})
    except Exception as error:  # noqa: BLE001 - system errors must map to a stable exit code
        _emit({"error": {"code": "system_error", "detail": type(error).__name__}})
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
