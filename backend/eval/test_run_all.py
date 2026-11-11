"""Runner failure isolation and persisted-summary regression checks."""

from types import SimpleNamespace

import pytest

from eval import run_all


@pytest.mark.parametrize("failure", [None, "exit", "launch"])
def test_order_failure_isolation_and_readback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: str | None,
) -> None:
    calls = []
    saved = {}
    persisted = {"kpis": [{"id": "kpi3", "name": "Saved SME hit", "value": None,
                           "target": .7, "pass": None, "n": 0}],
                 "go_no_go": {"pass": False, "met_count": 0, "rule": "saved rule"}}

    def command(args: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append(args[-1])
        if len(calls) == 2 and failure == "launch":
            raise OSError("authored launch failure")
        return SimpleNamespace(returncode=7 if len(calls) == 2 and failure == "exit" else 0)

    def update(section: str, data: dict) -> None:
        saved[section] = data

    monkeypatch.setattr(run_all.subprocess, "run", command)
    monkeypatch.setattr(run_all, "update_metrics", update)
    monkeypatch.setattr(run_all, "read_metrics", lambda: persisted)
    assert run_all.main() == int(failure is not None)
    assert calls == [f"eval.{step}" for step in run_all.STEPS]
    assert all(row["seconds"] >= 0 for row in saved["run_all"]["steps"])
    assert saved["run_all"]["pass"] is (failure is None)
    output = capsys.readouterr().out
    assert "kpi3 | Saved SME hit | null | 0.7 | null | 0" in output
    assert "Rule: saved rule" in output
    assert ("FAILED" in output) is (failure is not None)
