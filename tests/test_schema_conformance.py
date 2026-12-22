"""Shared synthetic record fixtures for schema and CLI validation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from coordledger.check import load_schema
from coordledger.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "two-agent-ledger"
RECORDS = [
    ("operation", "ops/agent-a/agent-a-20261013-hard-reset.json", "title"),
    ("ack", "ack/agent-a-20261013-hard-reset.agent-b.json", "ack"),
    ("auth", "auth/agent-a-20261013-hard-reset.json", "owner_authorized"),
    ("heartbeat", "status/agent-a.json", "at"),
    ("evidence", "evidence/agent-b-20261010-worker-restart.json", "result"),
]


@pytest.mark.parametrize(("kind", "relative", "required"), RECORDS)
@pytest.mark.parametrize("change", ["valid", "missing", "extra", "boolean_version"])
def test_schema_and_cli_agree(
    tmp_path: Path, kind: str, relative: str, required: str, change: str
) -> None:
    ledger = tmp_path / "ledger"
    shutil.copytree(EXAMPLE, ledger)
    path = ledger / relative
    record: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if change == "missing":
        del record[required]
    elif change == "extra":
        record["unexpected"] = "synthetic"
    elif change == "boolean_version":
        record["schema_version"] = True
    path.write_text(json.dumps(record), encoding="utf-8")
    schema = load_schema(kind)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    expected = change == "valid"
    assert validator.is_valid(record) == expected
    assert main(["validate", "--ledger", str(ledger)]) == (0 if expected else 1)


def test_runtime_checks_participant_and_filename_beyond_schema(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger"
    shutil.copytree(EXAMPLE, ledger)
    path = ledger / "status" / "agent-a.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["participant"] = "unknown-agent"
    path.write_text(json.dumps(record), encoding="utf-8")
    validator = Draft202012Validator(load_schema("heartbeat"), format_checker=FormatChecker())
    assert validator.is_valid(record)
    assert main(["validate", "--ledger", str(ledger)]) == 1
