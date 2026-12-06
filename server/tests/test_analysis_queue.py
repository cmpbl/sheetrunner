from pathlib import Path

from analysis import Analyzer
from library import Library


def make(tmp_path: Path) -> Analyzer:
    # The worker threads are never started, so nothing runs Audiveris.
    return Analyzer(Library(tmp_path / "lib"), tmp_path / "ana", "/bin/true", timeout=1, workers=2)


def test_queue_order_and_prioritize(tmp_path):
    a = make(tmp_path)
    for sha in ("a", "b", "c"):
        a.enqueue(sha, pages=2)
    assert [a.status(s)["ahead"] for s in ("a", "b", "c")] == [0, 1, 2]
    a.prioritize("c")
    assert [a.status(s)["ahead"] for s in ("c", "a", "b")] == [0, 1, 2]
    a.enqueue("a", pages=2)  # already queued: no duplicate
    assert a._pending == ["c", "a", "b"]


def test_enqueue_counts_finished_pages(tmp_path):
    a = make(tmp_path)
    d = tmp_path / "ana" / "x"
    d.mkdir(parents=True)
    (d / "page-1.json").write_text("{}")
    a.enqueue("x", pages=3)
    assert a.status("x")["pages_done"] == 1
    a._pending.clear()
    a.enqueue("x", pages=3, reset=True)  # re-read discards earlier pages
    assert a.status("x")["pages_done"] == 0


def test_forget_drops_queued_piece(tmp_path):
    a = make(tmp_path)
    a.enqueue("gone", pages=1)
    a.forget("gone")
    assert a._pending == []
    assert not (tmp_path / "ana" / "gone").exists()
