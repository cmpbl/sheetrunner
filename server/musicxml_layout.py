"""
Turn Audiveris MusicXML for one PDF page into tappable, playable notes.

Audiveris exports layout in tenths of a staff space (10 tenths = distance
between two staff lines), measured on the scanned sheet:

  <print><system-layout>  system-margins/left-margin  x of the system
                          top-system-distance         y of the first system's top line
                          system-distance             gap from previous system's bottom line
  <print><staff-layout>   staff-distance              gap from the staff above's bottom line
  <measure width>         measure width
  <note default-x>        note head's left edge, relative to the measure's left

That gives every head's x directly. Its y follows from the staff's top line,
the clef and the pitch (Audiveris reports pitches as written on the staff). Positions are returned as fractions
of the sheet, which is the whole PDF page Audiveris rasterised, so the
client can place them on its own rendering of that page.

Timing is in quarter notes from the start of the page.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree as ET

from chords import Pitch
from harmony import assign_harmonies

# Note head widths in tenths (black head is ~1.2 staff spaces).
HEAD_WIDTH = 12.0
WHOLE_HEAD_WIDTH = 16.0
SMALL_HEAD_SCALE = 0.65  # grace and cue notes

# Heads further apart than this (tenths) start different time columns.
COLUMN_TOLERANCE = 6.0

# Diatonic number of the pitch a clef sign names (C0 = 0).
CLEF_PITCH = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7}


class LayoutError(Exception):
    """The MusicXML lacks layout information this module needs."""


@dataclass
class Note:
    id: int
    pitch: Pitch
    x: float  # tenths, head centre, sheet coordinates
    y: float
    width: float
    part: int
    staff: int
    voice: str
    system: int
    measure: str
    onset: float  # quarters from page start
    duration: float  # quarters, extended through ties
    written_duration: float
    grace: bool
    tie_start: bool
    tie_stop: bool
    tied_from: Optional[int] = None  # id of the note this one continues


@dataclass
class System:
    top: float
    bottom: float
    left: float
    right: float
    right_margin: float


@dataclass
class _PartState:
    divisions: Optional[int] = None
    staves: int = 1
    staff_lines: dict[int, int] = field(default_factory=dict)
    clefs: dict[int, tuple[str, int, int]] = field(default_factory=dict)  # staff -> (sign, line, octave change)


@dataclass
class _PageState:
    notes: list[Note] = field(default_factory=list)
    systems: list[System] = field(default_factory=list)
    beat: float = 0.0
    tempo: Optional[float] = None
    sheet_width: Optional[float] = None
    sheet_height: Optional[float] = None


def load_score(path: Path) -> ET.Element:
    """Read a .mxl (compressed) or .xml MusicXML file."""
    if path.suffix == ".mxl":
        with zipfile.ZipFile(path) as zf:
            container = ET.fromstring(zf.read("META-INF/container.xml"))
            rootfile = container.find(".//{*}rootfile")
            if rootfile is None:
                raise LayoutError(f"{path.name}: no rootfile in container.xml")
            return ET.fromstring(zf.read(rootfile.get("full-path")))
    return ET.parse(path).getroot()


def _num(el: Optional[ET.Element], path: str) -> Optional[float]:
    if el is None:
        return None
    found = el.find(path)
    return float(found.text) if found is not None and found.text else None


def _staff_bottom(top: float, lines: int) -> float:
    return top + (lines - 1) * 10.0


def _staff_distance(print_el: Optional[ET.Element], defaults: Optional[ET.Element], number: int) -> float:
    for source in (print_el, defaults):
        if source is None:
            continue
        for layout in source.findall("staff-layout"):
            n = layout.get("number")
            if n is None or int(n) == number:
                value = _num(layout, "staff-distance")
                if value is not None:
                    return value
    raise LayoutError(f"no staff-distance for staff {number}")


def _apply_attributes(attrs: ET.Element, st: _PartState) -> None:
    divisions = attrs.find("divisions")
    if divisions is not None:
        st.divisions = int(divisions.text)
    staves = attrs.find("staves")
    if staves is not None:
        st.staves = int(staves.text)
    for clef in attrs.findall("clef"):
        number = int(clef.get("number", "1"))
        sign = clef.findtext("sign")
        line = clef.findtext("line")
        change = clef.findtext("clef-octave-change")
        if sign in CLEF_PITCH:
            st.clefs[number] = (sign, int(line), int(change) if change else 0)
        else:
            # Percussion / TAB: no pitch-to-line mapping.
            st.clefs.pop(number, None)
    for details in attrs.findall("staff-details"):
        lines = details.findtext("staff-lines")
        if lines:
            st.staff_lines[int(details.get("number", "1"))] = int(lines)


def _is_printed(measure: ET.Element) -> bool:
    """
    Audiveris pads a part with dummy measures (no width, not printed) in the
    systems where it does not appear. That happens when it reads one system
    as different parts, e.g. a piano's two staves as two "Voice" parts.
    """
    return measure.get("width") is not None


def _parse_score(root: ET.Element, page: _PageState) -> None:
    if root.tag != "score-partwise":
        raise LayoutError(f"expected score-partwise, got {root.tag}")

    defaults = root.find("defaults")
    page_layout = defaults.find("page-layout") if defaults is not None else None
    if page_layout is None:
        raise LayoutError("no defaults/page-layout")
    page_width = _num(page_layout, "page-width")
    page_height = _num(page_layout, "page-height")
    margins = page_layout.find("page-margins")
    page_left = _num(margins, "left-margin")
    page_right = _num(margins, "right-margin")
    page_top = _num(margins, "top-margin")
    page_bottom = _num(margins, "bottom-margin")
    if None in (page_width, page_height, page_left, page_right, page_top, page_bottom):
        raise LayoutError("page-layout lacks page size or margins")
    # The sheet Audiveris rasterised is the page inside these margins. (A
    # system's right margin is Audiveris's own estimate and can be several
    # tenths off, so it does not give the sheet's width.)
    sheet_width = page_width - page_left - page_right
    sheet_height = page_height - page_top - page_bottom
    if page.sheet_height is not None and (
        abs(page.sheet_height - sheet_height) > 1 or abs(page.sheet_width - sheet_width) > 1
    ):
        raise LayoutError("movements on one page disagree on sheet size")
    page.sheet_width = sheet_width
    page.sheet_height = sheet_height
    default_system = defaults.find("system-layout")

    parts = [p for p in root.findall("part") if any(_is_printed(m) for m in p.findall("measure"))]
    if not parts:
        return
    measures_by_part = [p.findall("measure") for p in parts]
    count = len(measures_by_part[0])
    if any(len(m) != count for m in measures_by_part):
        raise LayoutError("parts have different measure counts")

    states = [_PartState() for _ in parts]
    # Keyed by pitch alone: Audiveris may read the same piano as different
    # parts from one system to the next, so a tie can cross parts.
    open_ties: dict[int, Note] = {}
    staff_tops: dict[tuple[int, int], float] = {}
    x_cursor = 0.0
    system: Optional[System] = None

    for i in range(count):
        all_measures = [mp[i] for mp in measures_by_part]

        # Staff counts and line counts must be known before laying out the
        # system. Only attributes ahead of the measure's notes apply yet: a clef
        # change at the end of a measure must not move the notes before it.
        for m, st in zip(all_measures, states):
            for el in m:
                if el.tag in ("note", "backup", "forward"):
                    break
                if el.tag == "attributes":
                    _apply_attributes(el, st)

        # Only the parts printed in this system take up staves and hold notes.
        printed = [(p_index, m, st) for p_index, (m, st) in enumerate(zip(all_measures, states)) if _is_printed(m)]
        if not printed:
            raise LayoutError(f"measure {all_measures[0].get('number')}: no part is printed")
        first = printed[0][1]
        first_print = first.find("print")

        new_system = system is None or (
            first_print is not None and first_print.get("new-system") == "yes"
        )
        if first_print is not None and first_print.get("new-page") == "yes":
            raise LayoutError("page break inside a single-page score")

        if new_system:
            layout = first_print.find("system-layout") if first_print is not None else None
            left = _num(layout, "system-margins/left-margin")
            right_margin = _num(layout, "system-margins/right-margin")
            if left is None:
                left = _num(default_system, "system-margins/left-margin")
            if right_margin is None:
                right_margin = _num(default_system, "system-margins/right-margin")
            if left is None or right_margin is None:
                raise LayoutError(f"measure {first.get('number')}: no system margins")

            top_distance = _num(layout, "top-system-distance")
            gap = _num(layout, "system-distance")
            if top_distance is not None:
                # Audiveris measures this from the top of the sheet, not from
                # the page margin, so it is already a sheet coordinate.
                top = top_distance
            elif gap is not None and page.systems:
                top = page.systems[-1].bottom + gap
            else:
                raise LayoutError(f"measure {first.get('number')}: cannot place system")

            prev_bottom: Optional[float] = None
            for p_index, m, st in printed:
                part_print = m.find("print")
                for staff in range(1, st.staves + 1):
                    if prev_bottom is None:
                        staff_top = top
                    else:
                        staff_top = prev_bottom + _staff_distance(part_print, defaults, staff)
                    staff_tops[(p_index, staff)] = staff_top
                    prev_bottom = _staff_bottom(staff_top, st.staff_lines.get(staff, 5))

            system = System(top=top, bottom=prev_bottom, left=left, right=left, right_margin=right_margin)
            page.systems.append(system)
            x_cursor = left

        width = first.get("width")
        measure_x = x_cursor
        x_cursor += float(width)
        system.right = x_cursor
        system_index = len(page.systems) - 1

        events: list[_Event] = []
        for p_index, m, st in printed:
            last_x: Optional[float] = None  # x of the previous non-chord note, for <chord/> members
            for el in m:
                if el.tag == "attributes":
                    _apply_attributes(el, st)
                elif el.tag == "direction":
                    # Octave-shift directions are ignored: Audiveris reports
                    # pitches as written on the staff, and it also detects
                    # 8va marks that aren't there (and never closes them).
                    for sound in el.iter("sound"):
                        if sound.get("tempo") and page.tempo is None:
                            page.tempo = float(sound.get("tempo"))
                elif el.tag == "sound":
                    if el.get("tempo") and page.tempo is None:
                        page.tempo = float(el.get("tempo"))
                elif el.tag == "note":
                    if st.divisions is None:
                        raise LayoutError(f"measure {m.get('number')}: note before divisions")
                    is_chord = el.find("chord") is not None
                    grace = el.find("grace") is not None
                    rest = el.find("rest")
                    if rest is not None and rest.get("measure") == "yes":
                        continue  # whole-bar rest: centred, so its x says nothing about time
                    default_x = el.get("default-x")
                    if default_x is None:
                        if rest is not None:
                            continue
                        raise LayoutError(f"measure {m.get('number')}: note without default-x")
                    x = float(default_x)
                    column_x = last_x if is_chord and last_x is not None else x
                    if not is_chord:
                        last_x = x
                    quarters = int(el.findtext("duration") or 0) / st.divisions
                    event = _Event(x=column_x, duration=0.0 if grace else quarters, grace=grace)
                    events.append(event)

                    pitch_el = el.find("pitch")
                    if pitch_el is None or el.get("print-object") == "no":
                        continue  # rest, unpitched, or invisible
                    staff = int(el.findtext("staff") or 1)
                    clef = st.clefs.get(staff)
                    if clef is None:
                        continue  # percussion or TAB staff
                    pitch = Pitch(
                        step=pitch_el.findtext("step"),
                        alter=round(float(pitch_el.findtext("alter") or 0)),
                        octave=int(pitch_el.findtext("octave")),
                    )

                    sign, line, change = clef
                    bottom_line = CLEF_PITCH[sign] - 2 * (line - 1) + 7 * change
                    lines = st.staff_lines.get(staff, 5)
                    top_line = bottom_line + 2 * (lines - 1)
                    y = staff_tops[(p_index, staff)] + (top_line - pitch.diatonic) * 5.0

                    head = WHOLE_HEAD_WIDTH if el.findtext("type") in ("whole", "breve") else HEAD_WIDTH
                    if grace or el.find("cue") is not None:
                        head *= SMALL_HEAD_SCALE
                    ties = {t.get("type") for t in el.findall("tie")}
                    event.note = Note(
                        id=-1,  # assigned once onsets are known, in time order
                        pitch=pitch,
                        x=measure_x + x + head / 2,
                        y=y,
                        width=head,
                        part=p_index,
                        staff=staff,
                        voice=el.findtext("voice") or "1",
                        system=system_index,
                        measure=m.get("number"),
                        onset=0.0,
                        duration=quarters,
                        written_duration=quarters,
                        grace=grace,
                        tie_start="start" in ties,
                        tie_stop="stop" in ties,
                    )

        measure_quarters = _assign_onsets(events)
        for event in sorted((e for e in events if e.note), key=lambda e: (e.onset, e.note.x)):
            note = event.note
            note.id = len(page.notes)
            note.onset = page.beat + event.onset
            key = note.pitch.midi
            if note.tie_stop and key in open_ties:
                origin = open_ties.pop(key)
                origin.duration += note.written_duration
                note.tied_from = origin.id
                if note.tie_start:
                    open_ties[key] = origin
            elif note.tie_start:
                open_ties[key] = note
            page.notes.append(note)
        page.beat += measure_quarters


@dataclass
class _Event:
    """A note or rest in one measure, before its onset is known."""

    x: float  # tenths from the measure's left edge (a chord member uses its chord's x)
    duration: float  # quarters; 0 for grace notes
    grace: bool
    note: Optional[Note] = None
    onset: float = 0.0


def _assign_onsets(events: list[_Event]) -> float:
    """
    Work out when each note and rest in a measure starts, the way a reader
    does: scan vertical columns left to right, and start each column when the
    earliest note or rest still sounding ends.

    This uses only what Audiveris reads reliably (x positions and note
    lengths). Its voice assignment, and so the backup/forward timing in the
    MusicXML, is often wrong in polyphonic music. Returns the measure length
    in quarters.
    """
    timed = sorted((e for e in events if not e.grace), key=lambda e: e.x)
    columns: list[list[_Event]] = []
    for e in timed:
        if columns and e.x - columns[-1][0].x <= COLUMN_TOLERANCE:
            columns[-1].append(e)
        else:
            columns.append([e])

    t = 0.0
    sounding: list[_Event] = []
    for i, column in enumerate(columns):
        for e in column:
            e.onset = t
        sounding = [e for e in sounding if e.onset + e.duration > t + 1e-6] + column
        if i + 1 < len(columns):
            t = min(e.onset + e.duration for e in sounding)
    length = max((e.onset + e.duration for e in timed), default=0.0)

    # Grace notes sound just before the next column at or after their x.
    for e in events:
        if e.grace:
            following = [c[0].onset for c in columns if c[0].x >= e.x]
            e.onset = following[0] if following else length
    return length


def parse_page(score_paths: list[Path]) -> dict:
    """
    Parse the MusicXML file(s) Audiveris produced for one page (it splits a
    page into several files when a new movement starts on it).
    """
    page = _PageState()
    for path in score_paths:
        _parse_score(load_score(path), page)

    if not page.systems:
        return {"outcome": "no_music"}

    sheet_width = page.sheet_width
    sheet_height = page.sheet_height

    def fx(v: float) -> float:
        return round(v / sheet_width, 5)

    def fy(v: float) -> float:
        return round(v / sheet_height, 5)

    result = {
        "outcome": "ok",
        "sheet": {"width_tenths": sheet_width, "height_tenths": sheet_height},
        "tempo": page.tempo,
        "beats": page.beat,
        "systems": [
            {"top": fy(s.top), "bottom": fy(s.bottom), "left": fx(s.left), "right": fx(s.right)}
            for s in page.systems
        ],
        "notes": [
            {
                "id": n.id,
                "x": fx(n.x),
                "y": fy(n.y),
                "w": fx(n.width),
                "name": n.pitch.name,
                "midi": n.pitch.midi,
                "part": n.part,
                "staff": n.staff,
                "system": n.system,
                "measure": n.measure,
                "onset": round(n.onset, 4),
                "duration": round(n.duration, 4),
                "grace": n.grace,
                "tied_from": n.tied_from,
            }
            for n in page.notes
        ],
    }
    result["chords"] = assign_harmonies(result["notes"])
    return result


def movement_order(path: Path) -> tuple[int, str]:
    """Sort key for Audiveris output files: 'x.mxl' before 'x.mvt2.mxl'."""
    match = re.search(r"\.mvt(\d+)\.", path.name)
    return (int(match.group(1)) if match else 0, path.name)
