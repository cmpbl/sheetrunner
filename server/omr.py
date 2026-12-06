"""Run Audiveris on a single-page PDF and collect its MusicXML output."""

from __future__ import annotations

import subprocess
from pathlib import Path

from musicxml_layout import movement_order


class OmrError(Exception):
    pass


class OmrInterrupted(Exception):
    """Audiveris was killed by a signal (e.g. the service restarting): try the page again later."""


# Killed by SIGTERM/SIGKILL, directly (negative) or via the launcher script (128 + n).
SIGNAL_EXITS = {-15, -9, 143, 137}


def run_audiveris(command: str, pdf: Path, out_dir: Path, timeout: int) -> list[Path]:
    """
    Transcribe `pdf` into `out_dir`. Returns the exported MusicXML files in
    movement order; an empty list means Audiveris found no music.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    args = [command, "-batch", "-export", "-output", str(out_dir), "--", str(pdf)]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise OmrError(f"Audiveris timed out after {timeout}s") from exc
    (out_dir / "audiveris.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    if proc.returncode in SIGNAL_EXITS:
        raise OmrInterrupted(f"Audiveris was killed (exit {proc.returncode})")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-5:]
        raise OmrError(f"Audiveris exited {proc.returncode}: {' | '.join(tail)}")
    scores = [p for p in out_dir.rglob("*") if p.suffix in (".mxl", ".xml") and p.is_file()]
    return sorted(scores, key=movement_order)
