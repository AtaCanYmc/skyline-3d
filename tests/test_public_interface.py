"""Nothing that users depend on disappears by accident."""

from __future__ import annotations

import json
from typing import Any

import pytest

from public_interface import RECORD, describe

HINT = "See docs/STABILITY.md. If this is intended, run: python tests/public_interface.py"


def _flat(value: Any, path: str = "") -> dict[str, Any]:
    if value in ({}, []):  # A command without arguments is public too.
        return {path: "empty"}
    if isinstance(value, dict):
        return {
            k: v for key, item in value.items() for k, v in _flat(item, f"{path}/{key}").items()
        }
    if isinstance(value, list):
        return {f"{path}/{item}": "listed" for item in value}
    return {path: value}


def test_public_interface_changes_only_on_purpose() -> None:
    pytest.importorskip("mcp")
    pytest.importorskip("fastapi")
    recorded = _flat(json.loads(RECORD.read_text(encoding="utf-8")))
    current = _flat(json.loads(json.dumps(describe())))
    removed = sorted(recorded.keys() - current.keys())
    changed = sorted(k for k in recorded.keys() & current.keys() if recorded[k] != current[k])
    added = sorted(current.keys() - recorded.keys())
    assert not removed, f"Removed from the public interface. {HINT}"
    assert not changed, f"Another default, order or kind in the public interface. {HINT}"
    assert not added, f"New in the public interface. {HINT}"
