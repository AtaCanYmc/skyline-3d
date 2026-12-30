"""Unit tests for worker process isolation, limits, and child error handling."""

from __future__ import annotations

import math
from typing import Any

import pytest

from skyline_3d import worker


class _FakeSender:
    def __init__(self) -> None:
        self.messages: list[tuple[str, Any]] = []

    def send(self, msg: tuple[str, Any]) -> None:
        self.messages.append(msg)


def test_limits_rejects_non_finite_and_invalid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    for bad_seconds in (0.0, -1.0, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="time limit"):
            worker.Limits(seconds=bad_seconds)

    monkeypatch.setattr(worker, "MEMORY_LIMIT_SUPPORTED", False)
    with pytest.raises(ValueError, match="needs Linux"):
        worker.Limits(memory_mb=2048)

    monkeypatch.setattr(worker, "MEMORY_LIMIT_SUPPORTED", True)
    with pytest.raises(ValueError, match="MB or more"):
        worker.Limits(memory_mb=512)

    valid = worker.Limits(seconds=30.0, memory_mb=2048)
    assert valid.seconds == 30.0
    assert valid.memory_mb == 2048


def test_child_reports_done_memory_expected_and_unexpected_errors() -> None:
    sender = _FakeSender()

    def ok_task(value: int, progress: Any) -> int:
        progress("working")
        return value * 2

    worker._child(sender, None, ok_task, (21,))  # type: ignore[arg-type]
    assert sender.messages == [("step", "working"), ("done", 42)]

    sender = _FakeSender()

    def oom_task(progress: Any) -> None:
        raise MemoryError("out of ram")

    worker._child(sender, None, oom_task, ())  # type: ignore[arg-type]
    assert sender.messages == [("memory", None)]

    sender = _FakeSender()

    def expected_err_task(progress: Any) -> None:
        raise ValueError("bad input")

    worker._child(sender, None, expected_err_task, ())  # type: ignore[arg-type]
    assert sender.messages == [("error", "bad input")]

    sender = _FakeSender()

    def unexpected_err_task(progress: Any) -> None:
        raise KeyError("secret internal key")

    worker._child(sender, None, unexpected_err_task, ())  # type: ignore[arg-type]
    assert len(sender.messages) == 1
    assert sender.messages[0][0] == "error"
    assert "secret" not in sender.messages[0][1]
