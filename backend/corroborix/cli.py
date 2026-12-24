"""Command-line interface for Corroborix.

Usage examples:
    python -m corroborix.cli health
    python -m corroborix.cli start-demo --config examples/live.yaml
    python -m corroborix.cli fault-trigger --config examples/live.yaml --scenario pool_exhaustion
    python -m corroborix.cli run --config examples/live.yaml
    python -m corroborix.cli report-export --config examples/live.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from corroborix.api.app import health

DEFAULT_LIVE_CONFIG = "examples/live.yaml"


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False, default=str))


def _command_health(_: argparse.Namespace) -> int:
    print(json.dumps(health(), sort_keys=True))
    return 0


def _command_start_demo(args: argparse.Namespace) -> int:
    import uvicorn

    from corroborix.config import load_config
    from corroborix.live.demo_app import create_demo_app
    from corroborix.live.runner import require_live_config

    config = load_config(args.config)
    require_live_config(config)
    assert config.live is not None
    parsed = urlsplit(config.live.demo.base_url)
    host = args.host or parsed.hostname or "127.0.0.1"
    port = args.port if args.port is not None else (parsed.port or 8100)
    app = create_demo_app(config.live.demo)
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


def _command_fault_trigger(args: argparse.Namespace) -> int:
    from corroborix.config import load_config
    from corroborix.live.control import trigger_demo_fault
    from corroborix.live.runner import require_live_config

    config = load_config(args.config)
    require_live_config(config)
    assert config.live is not None
    base_url = args.base_url or config.live.demo.base_url
    payload = trigger_demo_fault(
        base_url,
        args.scenario,
        enabled=not args.disable,
        timeout_s=args.timeout_s,
    )
    _print_json(payload)
    return 0


def _command_poll(args: argparse.Namespace) -> int:
    from corroborix.live.runner import poll_live

    results = poll_live(
        args.config,
        polls=args.polls,
        interval_s=args.interval,
        state_path=args.state_file,
    )
    _print_json(
        {
            "run_mode": "LIVE",
            "input_kind": "live_telemetry_http",
            "poll_count": len(results),
            "polls": [item.model_dump(mode="json") for item in results],
        }
    )
    return 0


def _command_run(args: argparse.Namespace) -> int:
    from corroborix.config import load_config
    from corroborix.live.runner import (
        require_live_config,
        resolve_output_path,
        run_live,
    )

    artifact = run_live(
        args.config,
        polls=args.polls,
        interval_s=args.interval,
        state_path=args.state_file,
        output_dir=args.output_dir,
    )
    if args.output_dir is not None:
        directory = resolve_output_path(args.output_dir)
    else:
        config = load_config(args.config)
        require_live_config(config)
        assert config.live is not None
        directory = resolve_output_path(config.live.output_dir)
    artifact_path = directory / f"{artifact.run_id}.json"
    _print_json(
        {
            "run_mode": artifact.run_mode,
            "input_kind": artifact.input_kind,
            "live_integration": artifact.live_integration,
            "run_id": artifact.run_id,
            "incident_id": artifact.incident_id,
            "outcome": artifact.outcome,
            "poll_count": artifact.poll_count,
            "diagnosis_status": (
                artifact.diagnosis.status if artifact.diagnosis is not None else None
            ),
            "confidence_grade": (
                artifact.diagnosis.confidence_grade
                if artifact.diagnosis is not None
                else None
            ),
            "removal_stability_status": (
                artifact.fragility.result.removal_stability.status
                if artifact.fragility is not None and artifact.fragility.result is not None
                else None
            ),
            "artifact_path": str(artifact_path),
        }
    )
    return 0


def _load_live_artifact(path: Path) -> Any:
    from corroborix.live.models import LiveRunArtifact

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"live run artifact could not be read: {path}") from exc
    try:
        return LiveRunArtifact.model_validate_json(raw)
    except Exception as exc:
        raise ValueError(f"live run artifact is invalid: {path}") from exc


def _command_report_export(args: argparse.Namespace) -> int:
    from corroborix.config import load_config
    from corroborix.live.report import build_live_report, write_live_report
    from corroborix.live.runner import require_live_config, resolve_output_path

    config = load_config(args.config)
    require_live_config(config)
    assert config.live is not None
    source_dir = resolve_output_path(config.live.output_dir)
    if args.artifact:
        artifact_path = Path(args.artifact)
    elif args.run_id:
        artifact_path = source_dir / f"{args.run_id}.json"
    else:
        artifact_path = source_dir / "latest.json"
    artifact = _load_live_artifact(artifact_path)
    report = build_live_report(artifact)
    destination = (
        resolve_output_path(args.output_dir)
        if args.output_dir
        else source_dir / "reports"
    )
    stem = f"{artifact.run_id}.report" if args.run_id else None
    written = write_live_report(
        report,
        destination,
        stem=stem,
        formats=args.format,
    )
    _print_json(
        {
            "report_mode": report["report_mode"],
            "run_id": report["run_id"],
            "incident_id": report["incident_id"],
            "artifact_path": str(artifact_path),
            "written": {key: str(value) for key, value in written.items()},
        }
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="corroborix")
    sub = parser.add_subparsers(dest="command", required=True)

    health_parser = sub.add_parser("health", help="Print the API health payload")
    health_parser.set_defaults(handler=_command_health)

    start_parser = sub.add_parser(
        "start-demo", help="Run the local demo telemetry service"
    )
    start_parser.add_argument("--config", default=DEFAULT_LIVE_CONFIG)
    start_parser.add_argument("--host", default=None)
    start_parser.add_argument("--port", type=int, default=None)
    start_parser.set_defaults(handler=_command_start_demo)

    fault_parser = sub.add_parser(
        "fault-trigger", help="Toggle a demo-only fault scenario on the demo app"
    )
    fault_parser.add_argument("--config", default=DEFAULT_LIVE_CONFIG)
    fault_parser.add_argument("--scenario", required=True)
    fault_parser.add_argument("--base-url", default=None)
    fault_parser.add_argument(
        "--disable",
        action="store_true",
        help="Disable the scenario instead of enabling it",
    )
    fault_parser.add_argument("--timeout-s", type=float, default=3.0)
    fault_parser.set_defaults(handler=_command_fault_trigger)

    poll_parser = sub.add_parser(
        "poll", help="Poll live telemetry and run T3 detection only"
    )
    poll_parser.add_argument("--config", default=DEFAULT_LIVE_CONFIG)
    poll_parser.add_argument("--polls", type=int, default=1)
    poll_parser.add_argument("--interval", type=float, default=None)
    poll_parser.add_argument("--state-file", default=None)
    poll_parser.set_defaults(handler=_command_poll)

    run_parser = sub.add_parser(
        "run",
        help="Poll live telemetry and investigate/diagnose the first new incident",
    )
    run_parser.add_argument("--config", default=DEFAULT_LIVE_CONFIG)
    run_parser.add_argument("--polls", type=int, default=1)
    run_parser.add_argument("--interval", type=float, default=None)
    run_parser.add_argument("--state-file", default=None)
    run_parser.add_argument("--output-dir", default=None)
    run_parser.set_defaults(handler=_command_run)

    export_parser = sub.add_parser(
        "report-export", help="Export a JSON and/or Markdown live report"
    )
    export_parser.add_argument("--config", default=DEFAULT_LIVE_CONFIG)
    export_parser.add_argument("--artifact", default=None)
    export_parser.add_argument("--run-id", default=None)
    export_parser.add_argument("--output-dir", default=None)
    export_parser.add_argument(
        "--format", choices=["json", "md", "both"], default="both"
    )
    export_parser.set_defaults(handler=_command_report_export)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
