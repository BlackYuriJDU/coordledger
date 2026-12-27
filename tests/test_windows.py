"""Tests for ``coordledger windows`` and the overlap warning of ``announce``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coordledger.cli import main
from coordledger.gate import list_windows


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    rc = main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


@pytest.fixture
def ledger(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    root = tmp_path / "ledger"
    assert main(["init", str(root), "--participants", "agent-a,agent-b,agent-c"]) == 0
    capsys.readouterr()
    return root


def _announce(
    ledger: Path,
    capsys: pytest.CaptureFixture[str],
    who: str,
    slug: str,
    utc: str,
    window_s: int,
    scope: str = "shared",
    status: str = "proposed",
    conflicts_with: str | None = None,
) -> tuple[str, str]:
    rc, out, err = _run(
        [
            "announce", "--ledger", str(ledger), "--as", who, "--slug", slug,
            "--kind", "service_restart", "--title", f"Restart {slug}", "--impact-scope", scope,
            "--utc", utc, "--window-s", str(window_s), "--rollback", "start the old version",
            "--status", status,
            *(["--conflicts-with", conflicts_with] if conflicts_with else []),
        ],
        capsys,
    )
    assert rc == 0, err
    return out.strip().rsplit("/", 1)[-1].removesuffix(".json"), err


def _set_status(ledger: Path, op_id: str, status: str) -> None:
    """Write a status straight into the record, as a claim or a finished operation leaves it."""
    (path,) = ledger.glob(f"ops/*/{op_id}.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["status"] = status
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def _windows_json(ledger: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> dict:
    rc, out, err = _run(["windows", "--ledger", str(ledger), "--json", *extra], capsys)
    assert rc == 0, err
    return json.loads(out)


def _overlaps(payload: dict) -> dict[str, list[str]]:
    return {w["id"]: w["overlaps"] for w in payload["windows"]}


def test_lists_windows_by_start_and_marks_shared_overlap(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    late, _ = _announce(ledger, capsys, "agent-b", "web", "2030-01-01T10:30:00Z", 600, "own_project")
    early, _ = _announce(ledger, capsys, "agent-a", "db", "2030-01-01T10:00:00Z", 3600)
    alone, _ = _announce(ledger, capsys, "agent-c", "cache", "2030-01-02T10:00:00Z", 600)

    payload = _windows_json(ledger, capsys)
    assert [w["id"] for w in payload["windows"]] == [early, late, alone]
    assert _overlaps(payload) == {early: [late], late: [early], alone: []}
    assert payload["overlapping"] == 2
    first = payload["windows"][0]
    assert first == {
        "id": early,
        "owner": "agent-a",
        "kind": "service_restart",
        "title": "Restart db",
        "impact_scope": "shared",
        "status": "proposed",
        "start": "2030-01-01T10:00:00Z",
        "end": "2030-01-01T11:00:00Z",
        "window_s": 3600,
        "overrunning": False,
        "overlaps": [late],
        "conflicts": [],
        "unknown_conflicts": [],
    }

    rc, out, _ = _run(["windows", "--ledger", str(ledger)], capsys)
    assert rc == 0
    lines = out.splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("2030-01-01T10:00:00Z  2030-01-01T11:00:00Z  shared")
    assert lines[0].endswith(f"OVERLAPS {late}")
    assert "OVERLAPS" not in lines[2]


def test_two_own_project_windows_or_one_owner_do_not_overlap(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _announce(ledger, capsys, "agent-a", "one", "2030-01-01T10:00:00Z", 3600, "own_project")
    _announce(ledger, capsys, "agent-b", "two", "2030-01-01T10:10:00Z", 600, "own_project")
    _announce(ledger, capsys, "agent-c", "three", "2030-01-01T12:00:00Z", 3600)
    _announce(ledger, capsys, "agent-c", "four", "2030-01-01T12:30:00Z", 600)
    payload = _windows_json(ledger, capsys)
    assert all(w["overlaps"] == [] for w in payload["windows"])
    assert payload["overlapping"] == 0


def test_window_edges_follow_the_gate(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first, _ = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600)
    touching, _ = _announce(ledger, capsys, "agent-b", "touch", "2030-01-01T10:10:00Z", 600)
    apart, _ = _announce(ledger, capsys, "agent-c", "apart", "2030-01-01T10:20:01Z", 600)
    # A window that starts the second the other ends counts as overlapping, as in the gate.
    assert _overlaps(_windows_json(ledger, capsys)) == {
        first: [touching], touching: [first], apart: []
    }


def test_done_cancelled_failed_and_postponed_are_left_out(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    live, _ = _announce(ledger, capsys, "agent-a", "live", "2030-01-01T10:00:00Z", 3600)
    finished = {}
    for who, status in (("agent-b", "done"), ("agent-c", "cancelled"),
                        ("agent-b", "failed"), ("agent-c", "postponed")):
        op_id, _ = _announce(ledger, capsys, who, status, "2030-01-01T10:15:00Z", 600)
        _set_status(ledger, op_id, status)
        finished[op_id] = status

    payload = _windows_json(ledger, capsys)
    assert [w["id"] for w in payload["windows"]] == [live]
    assert payload["windows"][0]["overlaps"] == []

    everything = _windows_json(ledger, capsys, "--include-terminal")
    assert {w["id"] for w in everything["windows"]} == {live, *finished}
    assert all(w["overlaps"] == [] for w in everything["windows"])
    assert {w["id"]: w["status"] for w in everything["windows"] if w["id"] != live} == finished


def test_started_operation_past_its_window_stays_open_until_now(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    running, _ = _announce(ledger, capsys, "agent-a", "run", "2030-01-01T10:00:00Z", 600)
    _set_status(ledger, running, "started")
    later, _ = _announce(ledger, capsys, "agent-b", "later", "2030-01-01T11:00:00Z", 600)

    on_time = _windows_json(ledger, capsys, "--now", "2030-01-01T10:05:00Z")
    assert _overlaps(on_time) == {running: [], later: []}

    late = _windows_json(ledger, capsys, "--now", "2030-01-01T11:30:00Z")
    assert _overlaps(late) == {running: [later], later: [running]}
    assert late["windows"][0]["overrunning"] is True
    assert late["windows"][0]["end"] == "2030-01-01T10:10:00Z"

    rc, out, _ = _run(["windows", "--ledger", str(ledger), "--now", "2030-01-01T11:30:00Z"], capsys)
    assert rc == 0
    assert "(running past its window)" in out.splitlines()[0]


def test_from_and_to_keep_windows_that_touch_the_range(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    early, _ = _announce(ledger, capsys, "agent-a", "early", "2030-01-01T08:00:00Z", 3600)
    middle, _ = _announce(ledger, capsys, "agent-b", "middle", "2030-01-01T10:00:00Z", 3600)
    late, _ = _announce(ledger, capsys, "agent-c", "late", "2030-01-01T12:00:00Z", 3600)

    def ids(*extra: str) -> list[str]:
        return [w["id"] for w in _windows_json(ledger, capsys, *extra)["windows"]]

    assert ids("--from", "2030-01-01T09:00:00Z") == [early, middle, late]
    assert ids("--from", "2030-01-01T09:00:01Z") == [middle, late]
    assert ids("--to", "2030-01-01T10:00:00Z") == [early, middle]
    assert ids("--from", "2030-01-01T10:30:00Z", "--to", "2030-01-01T11:30:00Z") == [middle]

    rc, _, err = _run(
        ["windows", "--ledger", str(ledger), "--from", "2030-01-02T00:00:00Z",
         "--to", "2030-01-01T00:00:00Z"],
        capsys,
    )
    assert rc == 2
    assert "earlier than --from" in err
    rc, _, err = _run(["windows", "--ledger", str(ledger), "--from", "soon"], capsys)
    assert rc == 2


def test_overlap_with_a_window_outside_the_range_is_still_named(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shown, _ = _announce(ledger, capsys, "agent-a", "shown", "2030-01-01T10:00:00Z", 3600)
    hidden, _ = _announce(ledger, capsys, "agent-b", "hidden", "2030-01-01T10:59:00Z", 3600)
    payload = _windows_json(ledger, capsys, "--to", "2030-01-01T10:30:00Z")
    assert _overlaps(payload) == {shown: [hidden]}


def test_invalid_record_is_reported_and_skipped(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good, _ = _announce(ledger, capsys, "agent-a", "good", "2030-01-01T10:00:00Z", 600)
    (ledger / "ops" / "agent-b").mkdir(exist_ok=True)
    (ledger / "ops" / "agent-b" / "agent-b-20300101-broken.json").write_text("{", encoding="utf-8")

    rc, out, _ = _run(["windows", "--ledger", str(ledger), "--json"], capsys)
    assert rc == 1
    payload = json.loads(out)
    assert [w["id"] for w in payload["windows"]] == [good]
    assert payload["errors"][0]["path"] == "ops/agent-b/agent-b-20300101-broken.json"

    rc, out, _ = _run(["windows", "--ledger", str(ledger)], capsys)
    assert rc == 1
    assert out.startswith("FAIL ops/agent-b/agent-b-20300101-broken.json")


def test_empty_ledger(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc, out, _ = _run(["windows", "--ledger", str(ledger)], capsys)
    assert rc == 0
    assert out.strip() == "no planned windows"
    assert _windows_json(ledger, capsys) == {"windows": [], "overlapping": 0, "conflicting": 0}


def test_windows_reads_only_and_leaves_the_gate_alone(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    running, _ = _announce(ledger, capsys, "agent-a", "run", "2030-01-01T10:00:00Z", 3600)
    _set_status(ledger, running, "started")
    other, _ = _announce(ledger, capsys, "agent-b", "other", "2030-01-01T10:30:00Z", 600)

    def snapshot() -> dict[str, bytes]:
        return {str(p.relative_to(ledger)): p.read_bytes() for p in ledger.rglob("*") if p.is_file()}

    gate_argv = ["gate", other, "--ledger", str(ledger), "--as", "agent-b",
                 "--now", "2030-01-01T10:30:00Z", "--json"]
    rc_before, gate_before, _ = _run(gate_argv, capsys)
    before = snapshot()
    _windows_json(ledger, capsys)
    _run(["windows", "--ledger", str(ledger), "--include-terminal"], capsys)
    assert snapshot() == before
    rc_after, gate_after, _ = _run(gate_argv, capsys)
    assert (rc_after, gate_after) == (rc_before, gate_before)
    assert rc_before == 1


def test_announce_warns_about_an_overlap_but_still_writes(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, err = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 3600)
    assert err == ""
    second, err = _announce(ledger, capsys, "agent-b", "second", "2030-01-01T10:30:00Z", 600)
    assert (ledger / "ops" / "agent-b" / f"{second}.json").is_file()
    assert err.startswith(f"warning: the window overlaps {first} (owner agent-a, shared, proposed,")
    assert "2030-01-01T10:00:00Z to 2030-01-01T11:00:00Z" in err


def test_announce_is_quiet_without_overlap(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600, "own_project")
    _, err = _announce(ledger, capsys, "agent-b", "second", "2030-01-01T10:05:00Z", 600, "own_project")
    assert err == ""
    _, err = _announce(ledger, capsys, "agent-c", "third", "2030-01-01T11:00:00Z", 600)
    assert err == ""
    # An overlap with a postponed operation is no clash: its window no longer holds.
    _, err = _announce(
        ledger, capsys, "agent-a", "later", "2030-01-01T11:05:00Z", 600, status="postponed"
    )
    assert err == ""


def test_list_windows_function_matches_the_command(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _announce(ledger, capsys, "agent-a", "one", "2030-01-01T10:00:00Z", 600)
    _announce(ledger, capsys, "agent-b", "two", "2030-01-01T10:05:00Z", 600)
    windows, invalid = list_windows(ledger)
    assert invalid == []
    assert windows == _windows_json(ledger, capsys)["windows"]


def test_announce_says_when_an_invalid_record_was_not_compared(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (ledger / "ops" / "agent-b").mkdir(exist_ok=True)
    (ledger / "ops" / "agent-b" / "agent-b-20300101-broken.json").write_text("{", encoding="utf-8")
    _, err = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600)
    assert err == "warning: 1 invalid operation record was not compared; run validate\n"


def _conflicts(payload: dict) -> dict[str, list[str]]:
    return {w["id"]: w["conflicts"] for w in payload["windows"]}


def test_declared_conflict_is_shown_in_both_directions(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, _ = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600, "own_project")
    # Far apart and both own_project: the windows never overlap, the gate still refuses the pair.
    second, err = _announce(
        ledger, capsys, "agent-b", "second", "2030-01-02T10:00:00Z", 600, "own_project",
        conflicts_with=first,
    )
    third, _ = _announce(ledger, capsys, "agent-c", "third", "2030-01-03T10:00:00Z", 600, "own_project")
    payload = _windows_json(ledger, capsys)
    assert _conflicts(payload) == {first: [second], second: [first], third: []}
    assert _overlaps(payload) == {first: [], second: [], third: []}
    assert payload["conflicting"] == 2
    assert payload["overlapping"] == 0
    assert err.startswith(f"warning: declared conflict with {first} (owner agent-a, proposed,")

    rc, out, _ = _run(["windows", "--ledger", str(ledger)], capsys)
    assert rc == 0
    lines = out.splitlines()
    assert lines[0].endswith(f"CONFLICTS {second}")
    assert lines[1].endswith(f"CONFLICTS {first}")
    assert "CONFLICTS" not in lines[2]


def test_declared_conflict_with_one_owner_counts(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, _ = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600, "own_project")
    second, err = _announce(
        ledger, capsys, "agent-a", "second", "2030-01-01T12:00:00Z", 600, "own_project",
        conflicts_with=first,
    )
    assert _conflicts(_windows_json(ledger, capsys)) == {first: [second], second: [first]}
    assert f"declared conflict with {first}" in err


def test_announcing_an_operation_that_others_name_warns(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = "agent-b-20300101-later"
    first, _ = _announce(
        ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600, "own_project",
        conflicts_with=named,
    )
    later, err = _announce(ledger, capsys, "agent-b", "later", "2030-01-01T14:00:00Z", 600, "own_project")
    assert later == named
    assert err.startswith(f"warning: declared conflict with {first} (owner agent-a,")


def test_finished_or_postponed_partner_is_not_a_conflict_and_not_unknown(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    done, _ = _announce(ledger, capsys, "agent-b", "done", "2030-01-01T08:00:00Z", 600, "own_project")
    _set_status(ledger, done, "done")
    later, _ = _announce(ledger, capsys, "agent-c", "later", "2030-01-01T09:00:00Z", 600, "own_project",
                         status="postponed")
    live, err = _announce(
        ledger, capsys, "agent-a", "live", "2030-01-01T10:00:00Z", 600, "own_project",
        conflicts_with=f"{done},{later}",
    )
    assert err == ""
    payload = _windows_json(ledger, capsys)
    assert payload["windows"][0]["conflicts"] == []
    assert payload["windows"][0]["unknown_conflicts"] == []
    everything = _windows_json(ledger, capsys, "--include-terminal")
    assert all(w["conflicts"] == [] for w in everything["windows"])


def test_unknown_declared_id_is_named(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ghost = "agent-c-20300101-ghost"
    live, err = _announce(
        ledger, capsys, "agent-a", "live", "2030-01-01T10:00:00Z", 600, "own_project",
        conflicts_with=ghost,
    )
    assert err == f"warning: conflicts_with names {ghost}, which is not in the ledger\n"
    payload = _windows_json(ledger, capsys)
    assert payload["windows"][0]["unknown_conflicts"] == [ghost]
    assert payload["windows"][0]["conflicts"] == []
    assert payload["conflicting"] == 1
    rc, out, _ = _run(["windows", "--ledger", str(ledger)], capsys)
    assert out.rstrip().endswith(f"CONFLICTS {ghost} (unknown)")


def test_overlap_and_declared_conflict_are_both_shown(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, _ = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 3600)
    second, err = _announce(
        ledger, capsys, "agent-b", "second", "2030-01-01T10:30:00Z", 600, conflicts_with=first
    )
    payload = _windows_json(ledger, capsys)
    assert _overlaps(payload) == {first: [second], second: [first]}
    assert _conflicts(payload) == {first: [second], second: [first]}
    assert "the window overlaps" in err and "declared conflict with" in err


def test_the_gate_refuses_the_declared_pair_that_windows_shows(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, _ = _announce(ledger, capsys, "agent-a", "first", "2030-01-01T10:00:00Z", 600, "own_project")
    _set_status(ledger, first, "started")
    second, _ = _announce(
        ledger, capsys, "agent-b", "second", "2030-01-02T10:00:00Z", 600, "own_project",
        conflicts_with=first,
    )
    assert _conflicts(_windows_json(ledger, capsys))[second] == [first]
    rc, out, _ = _run(
        ["gate", second, "--ledger", str(ledger), "--as", "agent-b",
         "--now", "2030-01-02T10:00:00Z", "--json"],
        capsys,
    )
    assert rc == 1
    assert json.loads(out)["checks"]["no_active_conflict_op"] is False
