import os
from pathlib import Path

import pytest

from omr import OmrError, OmrInterrupted, run_audiveris


def fake(tmp_path: Path, body: str) -> str:
    script = tmp_path / "audiveris"
    script.write_text(f"#!/bin/sh\n{body}\n")
    os.chmod(script, 0o755)
    return str(script)


def test_killed_by_restart_is_an_interruption_not_a_failure(tmp_path):
    # The launcher script reports a SIGTERM'd JVM as 128 + 15.
    with pytest.raises(OmrInterrupted):
        run_audiveris(fake(tmp_path, "exit 143"), tmp_path / "p.pdf", tmp_path / "out", timeout=60)


def test_other_exits_are_failures(tmp_path):
    with pytest.raises(OmrError, match="exited 1"):
        run_audiveris(fake(tmp_path, "echo boom >&2; exit 1"), tmp_path / "p.pdf", tmp_path / "out", timeout=60)
