from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from corroborix.gateway import (
    FileBundleGateway,
    GatewayTargetError,
    OperationNotAllowed,
    PathContainmentError,
    WriteBlocked,
)
from corroborix.schemas.enums import Purpose

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "mvp_incident"


def _fixed_clock() -> datetime:
    return datetime(2026, 1, 15, 9, 15, 0, tzinfo=timezone.utc)


def _snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _make_bundle(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "bundle"
    (root / "logs").mkdir(parents=True)
    (root / "logs" / "events.log").write_bytes(
        b"2026-01-15T09:00:00Z INFO service started\n"
    )
    (root / "signals.json").write_bytes(
        json.dumps({"signals": [{"name": "error_rate", "value": 0.2}]}).encode("utf-8")
    )
    (root / "manifest.json").write_bytes(
        json.dumps(
            {
                "schema_version": "test-bundle-v1",
                "sources": [
                    {
                        "source_id": "service-logs",
                        "locator": "logs/events.log",
                        "emitter_id": "svc-a",
                        "lineage_id": "svc-a-instance-1",
                    },
                    {
                        "source_id": "signal-feed",
                        "locator": "signals.json",
                        "emitter_id": "monitor",
                        "lineage_id": "monitor-primary",
                    },
                ],
            }
        ).encode("utf-8")
    )
    outside = tmp_path / "outside-secret.txt"
    outside.write_bytes(b"DO NOT READ OR WRITE\n")
    return root, outside


def test_allowlisted_read_returns_content_and_provenance(tmp_path: Path) -> None:
    root, _ = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["list", "stat", "read_text"], clock=_fixed_clock)

    result = gateway.call("read_text", "./logs/events.log", purpose=Purpose.TRIAGE)

    expected_text = "2026-01-15T09:00:00Z INFO service started\n"
    expected_sha = hashlib.sha256(expected_text.encode("utf-8")).hexdigest()
    assert result.content == expected_text
    assert result.data is None
    assert result.provenance.source_id == "service-logs"
    assert result.provenance.locator == "logs/events.log"
    assert result.provenance.operation == "read_text"
    assert result.provenance.purpose == "TRIAGE"
    assert result.provenance.retrieved_at == "2026-01-15T09:15:00Z"
    assert result.provenance.raw_sha256 == expected_sha
    assert result.provenance.emitter_id == "svc-a"
    assert result.provenance.lineage_id == "svc-a-instance-1"
    assert result.provenance.read_only_verified is True
    assert gateway.audit_events[-1]["event"] == "TOOL_CALL"
    assert gateway.audit_events[-1]["locator"] == "logs/events.log"


def test_list_and_stat_are_deterministic_read_operations(tmp_path: Path) -> None:
    root, _ = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["list", "stat", "read_text"], clock=_fixed_clock)

    listing = gateway.call("list", "logs")
    stat = gateway.call("stat", "signals.json", source_id="explicit-source")

    assert listing.content is None
    assert listing.provenance.locator == "logs"
    assert listing.provenance.operation == "list"
    assert listing.provenance.source_id == "unmapped-source"
    assert len(listing.provenance.raw_sha256) == 64
    assert listing.data == {
        "locator": "logs",
        "entries": [{"name": "events.log", "locator": "logs/events.log", "kind": "file"}],
    }
    assert stat.content is None
    assert stat.data is not None
    assert stat.data["locator"] == "signals.json"
    assert stat.data["kind"] == "file"
    assert stat.data["size_bytes"] == (root / "signals.json").stat().st_size
    assert stat.provenance.source_id == "explicit-source"
    assert stat.provenance.emitter_id == "monitor"
    assert stat.provenance.raw_sha256 != listing.provenance.raw_sha256
    assert len(stat.provenance.raw_sha256) == 64
    assert [event["event"] for event in gateway.audit_events] == ["TOOL_CALL", "TOOL_CALL"]


@pytest.mark.parametrize(
    "locator",
    [
        "../outside-secret.txt",
        "logs/../../outside-secret.txt",
        "..\\outside-secret.txt",
        "logs\\..\\..\\outside-secret.txt",
        "logs/../signals.json",
    ],
)
def test_rejects_path_traversal(tmp_path: Path, locator: str) -> None:
    root, _ = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)

    with pytest.raises(PathContainmentError):
        gateway.call("read_text", locator, source_id="test-source")

    assert gateway.audit_events[-1]["event"] == "PATH_REJECTED"
    assert "DO NOT READ OR WRITE" not in json.dumps(gateway.audit_events)


def test_rejects_absolute_paths(tmp_path: Path) -> None:
    root, outside = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)

    locators = [str(outside), outside.as_posix(), "/etc/passwd", "C:\\Windows\\win.ini"]
    for locator in locators:
        with pytest.raises(PathContainmentError):
            gateway.call("read_text", locator, source_id="test-source")
        assert gateway.audit_events[-1]["event"] == "PATH_REJECTED"


def test_rejects_symlink_escape(tmp_path: Path) -> None:
    root, outside = _make_bundle(tmp_path)
    link = root / "escape.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable on this platform: {exc}")

    gateway = FileBundleGateway(root, ["read_text", "list", "stat"], clock=_fixed_clock)
    for operation, locator in [
        ("read_text", "escape.txt"),
        ("stat", "escape.txt"),
        ("list", "escape.txt"),
    ]:
        with pytest.raises(PathContainmentError):
            gateway.call(operation, locator, source_id="test-source")
        assert gateway.audit_events[-1]["event"] == "PATH_REJECTED"


def test_write_class_operations_are_not_exposed_and_are_blocked(tmp_path: Path) -> None:
    root, _ = _make_bundle(tmp_path)
    before = _snapshot(root)
    # Even a misconfigured allowlist must never enable write-class operations.
    gateway = FileBundleGateway(
        root,
        ["read_text", "write_text", "delete", "execute", "shell"],
        clock=_fixed_clock,
    )
    assert gateway.allowlist == ("read_text",)
    for method in ("write_text", "write_bytes", "delete", "remove", "execute", "shell"):
        assert not hasattr(gateway, method)

    for operation in (
        "write_text",
        "write_bytes",
        "delete",
        "remove",
        "rename",
        "update",
        "execute",
        "shell",
        "run_command",
        "frobnicate",
    ):
        with pytest.raises(WriteBlocked):
            gateway.call(operation, "logs/events.log", source_id="test-source")
        event = gateway.audit_events[-1]
        assert event["event"] == "WRITE_ATTEMPT_BLOCKED"
        assert event["operation"] == operation
        assert event["locator"] == "logs/events.log"

    assert _snapshot(root) == before
    assert set(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()) == set(
        before
    )


def test_non_allowlisted_read_operation_is_rejected(tmp_path: Path) -> None:
    root, _ = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)

    with pytest.raises(OperationNotAllowed):
        gateway.call("list", "logs", source_id="test-source")

    event = gateway.audit_events[-1]
    assert event["event"] == "OPERATION_NOT_ALLOWED"
    assert event["operation"] == "list"


def test_missing_target_is_reported_without_reading_outside_root(tmp_path: Path) -> None:
    root, _ = _make_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)

    with pytest.raises(GatewayTargetError):
        gateway.call("read_text", "does-not-exist.txt", source_id="test-source")
    assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"


def test_recorded_fixture_bundle_is_read_without_modification() -> None:
    before = _snapshot(FIXTURE_ROOT)
    gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )

    events = gateway.call("read_text", "logs/events.log")
    assert events.provenance.source_id == "service-logs"
    assert events.provenance.emitter_id == "orders-api"
    assert events.provenance.lineage_id == "orders-api-instance-1"
    assert "connection_pool_exhausted" in (events.content or "")
    assert events.provenance.read_only_verified is True

    manifest = gateway.call("read_text", "manifest.json", source_id="bundle-manifest")
    manifest_payload = json.loads(manifest.content or "{}")
    assert manifest_payload["input_kind"] == "recorded_replay_bundle"
    assert manifest_payload["recorded_replay"] is True
    assert manifest_payload["live_integration"] is False

    gateway.call("list", "logs")
    gateway.call("stat", "signals.json")
    for operation in ("write_text", "delete", "execute"):
        with pytest.raises(WriteBlocked):
            gateway.call(operation, "logs/events.log", source_id="test-source")

    assert _snapshot(FIXTURE_ROOT) == before
