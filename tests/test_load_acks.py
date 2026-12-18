"""Tests for error handling and ignore rules in coordledger.gate.load_acks."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from coordledger.check import LedgerConfig, load_config
from coordledger.gate import load_acks
from coordledger.ops import announce_operation, init_ledger, write_ack

OP_ID = "agent-a-20261013-ack-test"


@pytest.fixture
def ack_ledger(tmp_path: Path) -> tuple[Path, str, LedgerConfig]:
    init_ledger(tmp_path, participants=["agent-a", "agent-b"])
    announce_operation(
        tmp_path,
        "agent-a",
        op_id=OP_ID,
        kind="deploy",
        title="Ack gate test operation",
        impact_scope="shared",
        utc="2026-10-13T07:30:00Z",
        window_s=300,
        rollback="Revert change",
    )
    write_ack(tmp_path, "agent-b", OP_ID, at="2026-10-12T12:00:00Z")
    return tmp_path, OP_ID, load_config(tmp_path)


def test_ack_path_is_file_not_directory(
    ack_ledger: tuple[Path, str, LedgerConfig],
) -> None:
    ledger, op_id, config = ack_ledger
    ack_dir = ledger / "ack"
    shutil.rmtree(ack_dir)
    ack_dir.write_text("not a dir", encoding="utf-8")

    acks, errors = load_acks(ledger, op_id, config)
    assert acks == []
    assert any("not a directory" in e for e in errors)


def test_subdirectory_inside_ack_dir_is_recorded(
    ack_ledger: tuple[Path, str, LedgerConfig],
) -> None:
    ledger, op_id, config = ack_ledger
    (ledger / "ack" / "nested").mkdir()

    acks, errors = load_acks(ledger, op_id, config)
    assert len(acks) == 1
    assert any("unexpected subdirectory inside ack/" in e for e in errors)


def test_ack_file_with_non_object_json_is_recorded(
    ack_ledger: tuple[Path, str, LedgerConfig],
) -> None:
    ledger, op_id, config = ack_ledger
    (ledger / "ack" / f"{op_id}.agent-a.json").write_text("[1, 2, 3]", encoding="utf-8")

    acks, errors = load_acks(ledger, op_id, config)
    assert len(acks) == 1
    assert any("not a JSON object" in e for e in errors)


def test_ack_filename_without_two_stem_parts_is_recorded(
    ack_ledger: tuple[Path, str, LedgerConfig],
) -> None:
    ledger, op_id, config = ack_ledger
    orig = ledger / "ack" / f"{op_id}.agent-b.json"
    orig.rename(ledger / "ack" / f"{op_id}.agent-b.extra.json")

    acks, errors = load_acks(ledger, op_id, config)
    assert acks == []
    assert any("filename must be <operation-id>.<acker>.json" in e for e in errors)


@pytest.mark.parametrize(
    ("field", "bad_value", "expected_fragment"),
    [
        ("operation_id", "agent-a-20261013-other-op", "filename operation_id"),
        ("acker", "agent-a", "filename acker"),
    ],
)
def test_ack_field_mismatch_is_recorded(
    ack_ledger: tuple[Path, str, LedgerConfig],
    field: str,
    bad_value: str,
    expected_fragment: str,
) -> None:
    ledger, op_id, config = ack_ledger
    ack_path = ledger / "ack" / f"{op_id}.agent-b.json"
    obj = json.loads(ack_path.read_text(encoding="utf-8"))
    obj[field] = bad_value
    ack_path.write_text(json.dumps(obj), encoding="utf-8")

    acks, errors = load_acks(ledger, op_id, config)
    assert acks == []
    assert any(expected_fragment in e for e in errors)


def test_non_json_files_and_other_op_broken_files_are_ignored(
    ack_ledger: tuple[Path, str, LedgerConfig],
) -> None:
    ledger, op_id, config = ack_ledger
    (ledger / "ack" / "README.txt").write_text("notes", encoding="utf-8")
    (ledger / "ack" / "agent-a-20261014-unrelated.agent-b.json").write_text(
        "{not valid json", encoding="utf-8"
    )
    (ledger / "ack" / "agent-a-20261015-unrelated.agent-b.json").write_text(
        "[1, 2]", encoding="utf-8"
    )

    acks, errors = load_acks(ledger, op_id, config)
    assert len(acks) == 1
    assert errors == []
