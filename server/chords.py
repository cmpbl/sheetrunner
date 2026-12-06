"""
Name notes, intervals and chords from MusicXML-style pitches.

A pitch here is (step, alter, octave): step is one of C D E F G A B, alter is
semitones (-2..2), octave is scientific (middle C = C4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

STEP_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
STEP_INDEX = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}
ACCIDENTALS = {-2: "𝄫", -1: "♭", 0: "", 1: "♯", 2: "𝄪"}


@dataclass(frozen=True)
class Pitch:
    step: str
    alter: int
    octave: int

    @property
    def midi(self) -> int:
        return (self.octave + 1) * 12 + STEP_SEMITONES[self.step] + self.alter

    @property
    def pitch_class(self) -> int:
        return self.midi % 12

    @property
    def diatonic(self) -> int:
        """Diatonic step number (C0 = 0), used for staff placement."""
        return self.octave * 7 + STEP_INDEX[self.step]

    @property
    def spelled(self) -> str:
        """Name without octave, e.g. 'E♭'."""
        return f"{self.step}{ACCIDENTALS[self.alter]}"

    @property
    def name(self) -> str:
        """Name with octave, e.g. 'E♭4'."""
        return f"{self.spelled}{self.octave}"

    @classmethod
    def from_name(cls, name: str) -> "Pitch":
        """Parse a name produced by `name`, e.g. 'E♭4' or 'C𝄪-1'."""
        step, rest = name[0], name[1:]
        alter = 0
        for value, symbol in ACCIDENTALS.items():
            if symbol and rest.startswith(symbol):
                alter, rest = value, rest[len(symbol):]
                break
        return cls(step, alter, int(rest))


# (symbol suffix, long name, intervals above the root). Order is the
# tie-break when two templates fit equally well: common chords first.
CHORD_TEMPLATES: list[tuple[str, str, frozenset[int]]] = [
    ("", "major", frozenset({0, 4, 7})),
    ("m", "minor", frozenset({0, 3, 7})),
    ("7", "dominant 7th", frozenset({0, 4, 7, 10})),
    ("maj7", "major 7th", frozenset({0, 4, 7, 11})),
    ("m7", "minor 7th", frozenset({0, 3, 7, 10})),
    ("dim", "diminished", frozenset({0, 3, 6})),
    ("aug", "augmented", frozenset({0, 4, 8})),
    ("m7♭5", "half-diminished 7th", frozenset({0, 3, 6, 10})),
    ("dim7", "diminished 7th", frozenset({0, 3, 6, 9})),
    ("sus4", "suspended 4th", frozenset({0, 5, 7})),
    ("sus2", "suspended 2nd", frozenset({0, 2, 7})),
    ("6", "major 6th", frozenset({0, 4, 7, 9})),
    ("m6", "minor 6th", frozenset({0, 3, 7, 9})),
    ("7sus4", "dominant 7th suspended 4th", frozenset({0, 5, 7, 10})),
    ("m(maj7)", "minor-major 7th", frozenset({0, 3, 7, 11})),
    ("add9", "major add 9", frozenset({0, 2, 4, 7})),
    ("m(add9)", "minor add 9", frozenset({0, 2, 3, 7})),
    ("9", "dominant 9th", frozenset({0, 2, 4, 7, 10})),
    ("maj9", "major 9th", frozenset({0, 2, 4, 7, 11})),
    ("m9", "minor 9th", frozenset({0, 2, 3, 7, 10})),
    ("7(no5)", "dominant 7th, no 5th", frozenset({0, 4, 10})),
    ("maj7(no5)", "major 7th, no 5th", frozenset({0, 4, 11})),
    ("m7(no5)", "minor 7th, no 5th", frozenset({0, 3, 10})),
]

INTERVAL_NAMES = {
    1: "minor 2nd",
    2: "major 2nd",
    3: "minor 3rd",
    4: "major 3rd",
    5: "perfect 4th",
    6: "tritone",
    7: "perfect 5th",
    8: "minor 6th",
    9: "major 6th",
    10: "minor 7th",
    11: "major 7th",
}

# Which inversion a chord is in, from the bass note's interval above the root.
INVERSIONS = {3: "first", 4: "first", 6: "second", 7: "second", 8: "second", 9: "third", 10: "third", 11: "third"}


def describe(pitches: list[Pitch]) -> Optional[dict]:
    """
    Describe a set of simultaneous pitches.

    Returns None when there is nothing to describe (a single pitch class,
    e.g. one note or an octave). Otherwise returns a dict with:
      kind    "interval" | "chord" | "cluster"
      symbol  short label, e.g. "G7/B", "M3"
      name    long label, e.g. "G dominant 7th, first inversion"
      notes   the pitch names, lowest first
    """
    ordered = sorted(set(pitches), key=lambda p: p.midi)
    notes = [p.name for p in ordered]
    pcs = {p.pitch_class for p in ordered}
    if len(pcs) < 2:
        return None

    bass = ordered[0]
    # Spell each pitch class the way the lowest note of that class is written.
    spelling: dict[int, Pitch] = {}
    for p in ordered:
        spelling.setdefault(p.pitch_class, p)

    if len(pcs) == 2:
        upper = next(spelling[pc] for pc in pcs if pc != bass.pitch_class)
        semis = (upper.pitch_class - bass.pitch_class) % 12
        return {
            "kind": "interval",
            "symbol": f"{bass.spelled}–{upper.spelled}",
            "name": INTERVAL_NAMES[semis],
            "notes": notes,
        }

    best = None  # (score tuple, root pc, template)
    for root_pc in pcs:
        intervals = frozenset((pc - root_pc) % 12 for pc in pcs)
        for priority, template in enumerate(CHORD_TEMPLATES):
            if intervals != template[2]:
                continue
            score = (root_pc == bass.pitch_class, -priority)
            if best is None or score > best[0]:
                best = (score, root_pc, template)

    if best is None:
        return {
            "kind": "cluster",
            "symbol": " ".join(spelling[pc].spelled for pc in sorted(pcs, key=lambda pc: (pc - bass.pitch_class) % 12)),
            "name": "unrecognised chord",
            "notes": notes,
        }

    _, root_pc, (suffix, long_name, _) = best
    root = spelling[root_pc]
    symbol = f"{root.spelled}{suffix}"
    name = f"{root.spelled} {long_name}"
    if root_pc != bass.pitch_class:
        symbol += f"/{bass.spelled}"
        bass_interval = (bass.pitch_class - root_pc) % 12
        if bass_interval in INVERSIONS:
            name += f", {INVERSIONS[bass_interval]} inversion"
        else:
            name += f", {bass.spelled} in the bass"
    return {"kind": "chord", "symbol": symbol, "name": name, "notes": notes}
