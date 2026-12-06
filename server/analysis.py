"""
Background note recognition.

A small pool of worker threads (ANALYSIS_WORKERS, two by default: one
Audiveris run uses about two cores) reads one PDF each. Each page is split
into its own PDF and transcribed separately, so results map one-to-one onto
PDF pages and progress can be reported per page.

The queue is ordered: a piece someone opens jumps to the front, and status
reports how many pieces are ahead of a queued one. A piece interrupted by a
restart resumes from its first unfinished page.

Layout of the analysis directory:
  <sha256>/status.json     {"state", "pages_done", "pages_total", "error"}
  <sha256>/page-<n>.json   parse_page() output, plus "outcome"/"error"
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from pypdf import PdfReader, PdfWriter

from library import Library
from musicxml_layout import LayoutError, parse_page
from omr import OmrError, OmrInterrupted, run_audiveris

logger = logging.getLogger("analysis")

ACTIVE_STATES = ("queued", "processing")


class Analyzer:
    def __init__(self, library: Library, root: Path, audiveris_cmd: Optional[str], timeout: int, workers: int):
        if workers < 1:
            raise ValueError("ANALYSIS_WORKERS must be at least 1")
        self.library = library
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.audiveris_cmd = audiveris_cmd
        self.timeout = timeout
        self.workers = workers
        self._pending: list[str] = []  # waiting, in the order they will run
        self._running: set[str] = set()
        self._cond = threading.Condition()
        self._threads: list[threading.Thread] = []

    @property
    def enabled(self) -> bool:
        return self.audiveris_cmd is not None

    # --- status ---------------------------------------------------------

    def _dir(self, sha: str) -> Path:
        return self.root / sha

    def status(self, sha: str) -> dict:
        if not self.enabled:
            return {"state": "disabled", "pages_done": 0, "pages_total": 0, "error": None, "ahead": None}
        path = self._dir(sha) / "status.json"
        if not path.exists():
            return {"state": "pending", "pages_done": 0, "pages_total": 0, "error": None, "ahead": None}
        status = json.loads(path.read_text())
        with self._cond:
            status["ahead"] = self._pending.index(sha) if sha in self._pending else None
        return status

    def _write_status(self, sha: str, **status) -> None:
        d = self._dir(sha)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "status.json.tmp"
        tmp.write_text(json.dumps(status))
        tmp.replace(d / "status.json")

    def pages(self, sha: str, total: int) -> list[Optional[dict]]:
        d = self._dir(sha)
        result: list[Optional[dict]] = []
        for n in range(1, total + 1):
            path = d / f"page-{n}.json"
            result.append(json.loads(path.read_text()) if path.exists() else None)
        return result

    # --- queue ----------------------------------------------------------

    def start(self) -> None:
        if not self.enabled:
            logger.warning("AUDIVERIS_CMD is not set: note recognition is disabled")
            return
        for info in self.library.list():
            if self.status(info.sha256)["state"] in ("pending",) + ACTIVE_STATES:
                self.enqueue(info.sha256, info.pages)
        for i in range(self.workers):
            thread = threading.Thread(target=self._run, name=f"analysis-{i + 1}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def enqueue(self, sha: str, pages: int, reset: bool = False) -> None:
        if not self.enabled:
            return
        with self._cond:
            if sha in self._pending or sha in self._running:
                return
            if reset and self._dir(sha).exists():
                shutil.rmtree(self._dir(sha))
            done = sum(1 for n in range(1, pages + 1) if (self._dir(sha) / f"page-{n}.json").exists())
            self._write_status(sha, state="queued", pages_done=done, pages_total=pages, error=None)
            self._pending.append(sha)
            self._cond.notify()

    def prioritize(self, sha: str) -> None:
        """Move a waiting piece to the front of the queue (someone is looking at it)."""
        with self._cond:
            if sha in self._pending and self._pending[0] != sha:
                self._pending.remove(sha)
                self._pending.insert(0, sha)

    def forget(self, sha: str) -> None:
        """Drop results for a hash no longer in the library (a running worker cleans up after itself)."""
        if sha in self.library.hashes():
            return
        with self._cond:
            if sha in self._pending:
                self._pending.remove(sha)
            if sha not in self._running and self._dir(sha).exists():
                shutil.rmtree(self._dir(sha))

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._pending:
                    self._cond.wait()
                sha = self._pending.pop(0)
                self._running.add(sha)
            try:
                self._process(sha)
            except OmrInterrupted as exc:
                # Shutting down: leave the piece queued so the next start resumes it.
                logger.warning("analysis of %s interrupted: %s", sha, exc)
            except Exception as exc:
                logger.exception("analysis of %s failed", sha)
                self._write_status(sha, state="failed", pages_done=0, pages_total=0, error=str(exc))
            finally:
                with self._cond:
                    self._running.discard(sha)
                if sha not in self.library.hashes() and self._dir(sha).exists():
                    shutil.rmtree(self._dir(sha))

    def _source_for(self, sha: str) -> Optional[Path]:
        for info in self.library.list():
            if info.sha256 == sha:
                return self.library.path_for(info.name)
        return None

    def _process(self, sha: str) -> None:
        source = self._source_for(sha)
        if source is None:
            return  # deleted while queued
        reader = PdfReader(source)
        total = len(reader.pages)
        d = self._dir(sha)
        started = time.monotonic()
        logger.info("analysing %s (%d pages)", source.name, total)

        for n in range(1, total + 1):
            if (d / f"page-{n}.json").exists():
                continue  # finished before a restart
            if self._source_for(sha) is None:
                return  # deleted mid-run
            self._write_status(sha, state="processing", pages_done=n - 1, pages_total=total, error=None)
            with tempfile.TemporaryDirectory(prefix="sheetrunner-") as tmp:
                tmp_dir = Path(tmp)
                page_pdf = tmp_dir / f"page-{n}.pdf"
                writer = PdfWriter()
                writer.add_page(reader.pages[n - 1])
                with open(page_pdf, "wb") as f:
                    writer.write(f)
                try:
                    scores = run_audiveris(self.audiveris_cmd, page_pdf, tmp_dir / "out", self.timeout)
                    result = parse_page(scores) if scores else {"outcome": "no_music"}
                except (OmrError, LayoutError) as exc:
                    logger.warning("%s page %d: %s", source.name, n, exc)
                    result = {"outcome": "error", "error": str(exc)}
                    log = tmp_dir / "out" / "audiveris.log"
                    if log.exists():
                        shutil.copy(log, d / f"page-{n}.audiveris.log")
            result["page"] = n
            tmp_json = d / f"page-{n}.json.tmp"
            tmp_json.write_text(json.dumps(result))
            tmp_json.replace(d / f"page-{n}.json")

        self._write_status(sha, state="done", pages_done=total, pages_total=total, error=None)
        logger.info("analysed %s in %.0fs", source.name, time.monotonic() - started)
