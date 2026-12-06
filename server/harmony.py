"""
Name the harmony around each note of a parsed page.

Works on the page's saved note dicts (see musicxml_layout.parse_page), so
results already on disk can be recomputed without running Audiveris again.

The harmony around a note spans the longest note sounding at its onset
(often a held bass note) and takes in every note sounding during that span.
Broken chords and arpeggios, where only two or three notes sound at any
instant, then read as the chord they spell out. Written durations are used,
so the span never crosses a barline.

All parts are taken together: these are piano scores, and Audiveris often
reads one piano as several parts (a part per staff, say).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from chords import Pitch, describe

EPS = 1e-6


def _written_durations(notes: list[dict]) -> dict[int, float]:
    """A tie's first note carries the whole tied length; take the rest back off."""
    tied_on: dict[int, float] = defaultdict(float)
    for n in notes:
        if n["tied_from"] is not None:
            tied_on[n["tied_from"]] += n["duration"]
    return {n["id"]: n["duration"] - tied_on[n["id"]] for n in notes}


def assign_harmonies(notes: list[dict]) -> list[dict]:
    """
    Set each note's "chord" to an index into the returned list (or None when
    only one pitch class sounds). Each chord entry lists the ids of exactly
    the notes it was built from, so the same harmony in two bars gets two
    entries, each highlighting its own bar.
    """
    written = _written_durations(notes)

    def length(n: dict) -> float:
        return max(written[n["id"]], 1e-3)

    def sounds_at(n: dict, t: float) -> bool:
        return n["onset"] <= t + EPS and t < n["onset"] + length(n) - EPS

    sounding = [n for n in notes if not n["grace"]]

    chords: list[dict] = []
    index_by_members: dict[tuple[int, ...], Optional[int]] = {}
    for n in notes:
        if n["grace"]:
            members = [n]
        else:
            anchor = max((m for m in sounding if sounds_at(m, n["onset"])), key=length)
            start, end = anchor["onset"], anchor["onset"] + length(anchor)
            members = [m for m in sounding if m["onset"] < end - EPS and m["onset"] + length(m) > start + EPS]

        key = tuple(sorted(m["id"] for m in members))
        if key not in index_by_members:
            info = describe([Pitch.from_name(m["name"]) for m in members])
            if info is None:
                index_by_members[key] = None
            else:
                info["note_ids"] = list(key)
                index_by_members[key] = len(chords)
                chords.append(info)
        n["chord"] = index_by_members[key]
    return chords
