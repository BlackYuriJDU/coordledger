"""Tests for refusal and not-found paths of coordledger.gate.load_operation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from coordledger.check import load_config
from coordledger.gate import load_operation
from coordledger.ops import announce_operation, init_ledger

OP_ID = "agent-a-20261013-hard-reset"


def _make_ledger(tmp_path: Path) -> tuple[Path, str]:
    init_ledger(
        tmp_path,
        participants=["agent-a", "agent-b"],
        prerequisites={"hard_reset": {"backup_verified": "pass"}},
    )
    announce_operation(
        tmp_path,
        "agent-a",
        op_id=OP_ID,
        kind="hard_reset",
        title="Planned host reboot",
        services=["whole-host"],
        impact_scope="shared",
        utc="2026-10-13T07:30:00Z",
        window_s=900,
        rollback="Boot previous kernel entry",
        backup_ready=True,
        backup_detail="Verified snapshot",
        prerequisites={"backup_verified": "pass"},
        status="ready",
    )
    return tmp_path, OP_ID


def test_ops_is_file_not_directory(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    shutil.rmtree(ledger / "ops")
    (ledger / "ops").write_text("not a dir\n", encoding="utf-8")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "ops is not a directory" in err


def test_symlink_inside_ops_is_refused(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir(exist_ok=True)
    link_path = ledger / "ops" / "linked-owner"
    try:
        link_path.symlink_to(outside, target_is_directory=True)
    except PermissionError:
        pytest.skip("symlinks require elevated privileges on this platform")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "symlink not allowed inside ledger" in err


def test_operation_path_is_directory(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    op_path = ledger / "ops" / "agent-a" / f"{op_id}.json"
    op_path.unlink()
    op_path.mkdir()

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "is not a regular file" in err


def test_duplicate_operation_id_under_two_owners(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    src = ledger / "ops" / "agent-a" / f"{op_id}.json"
    dup_dir = ledger / "ops" / "agent-b"
    dup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dup_dir / f"{op_id}.json")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "duplicate operation id" in err


def test_owner_directory_not_in_configured_participants(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    src = ledger / "ops" / "agent-a" / f"{op_id}.json"
    rogue_dir = ledger / "ops" / "agent-c"
    rogue_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(rogue_dir / f"{op_id}.json"))

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "not in configured participants" in err


def test_operation_json_not_object(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    op_path = ledger / "ops" / "agent-a" / f"{op_id}.json"
    op_path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "is not a JSON object" in err


def test_operation_id_mismatch(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    op_path = ledger / "ops" / "agent-a" / f"{op_id}.json"
    data = json.loads(op_path.read_text(encoding="utf-8"))
    data["id"] = "agent-a-20261013-other-op"
    op_path.write_text(json.dumps(data), encoding="utf-8")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is not None
    assert "operation id mismatch" in err


def test_missing_ops_dir_returns_none(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    shutil.rmtree(ledger / "ops")

    op, err = load_operation(ledger, op_id, config)
    assert op is None
    assert err is None


def test_unknown_operation_id_returns_none(tmp_path: Path) -> None:
    ledger, _ = _make_ledger(tmp_path)
    config = load_config(ledger)

    op, err = load_operation(ledger, "agent-a-20261013-missing", config)
    assert op is None
    assert err is None


def test_plain_files_in_ops_dir_are_skipped(tmp_path: Path) -> None:
    ledger, op_id = _make_ledger(tmp_path)
    config = load_config(ledger)
    (ledger / "ops" / "README.txt").write_text("ignore me\n", encoding="utf-8")

    op, err = load_operation(ledger, op_id, config)
    assert err is None
    assert op is not None
    assert op["id"] == op_id
