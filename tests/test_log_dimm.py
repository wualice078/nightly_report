#!/usr/bin/env python3
"""Tests for the standalone DIMM fetch."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "log_dimm", ROOT / "mountain_deploy" / "log_dimm.py"
)
assert spec is not None and spec.loader is not None
log_dimm = importlib.util.module_from_spec(spec)
sys.modules["log_dimm"] = log_dimm
spec.loader.exec_module(log_dimm)


def test_parse_dimm_last() -> None:
    parsed = log_dimm.parse_dimm_last(" 2026-12-09T07:28:24: Current seeing=1.234\n")
    assert parsed == ("2026-12-09T07:28:24", "1.234")
    assert log_dimm.format_log_line(*parsed) == "2026-12-09T07:28:24Z 1.234"
    assert log_dimm.parse_dimm_last("") is None
    assert log_dimm.parse_dimm_last("not a seeing line") is None


def test_append_skips_the_same_timestamp() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dimm.logs"
        assert log_dimm.append_if_new(path, "2026-12-09T07:28:24", "1.234")
        assert not log_dimm.append_if_new(path, "2026-12-09T07:28:24", "1.234")
        assert log_dimm.append_if_new(path, "2026-12-09T08:01:00", "1.100")
        assert path.read_text().splitlines() == [
            "2026-12-09T07:28:24Z 1.234",
            "2026-12-09T08:01:00Z 1.100",
        ]


def main() -> int:
    test_parse_dimm_last()
    test_append_skips_the_same_timestamp()
    print("ok (2 tests)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
