"""
parse_page against a hand-written score shaped like Audiveris output:
one piano part (treble + bass), two systems, a tie across the barline.
"""

from pathlib import Path

import pytest


def approx(v):
    """Output fractions are rounded to 5 decimals."""
    return pytest.approx(v, abs=1e-5)

from musicxml_layout import LayoutError, movement_order, parse_page

SCORE = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <defaults>
    <scaling><millimeters>7</millimeters><tenths>40</tenths></scaling>
    <page-layout>
      <page-height>1200</page-height>
      <page-width>1000</page-width>
      <page-margins type="both">
        <left-margin>50</left-margin><right-margin>50</right-margin>
        <top-margin>100</top-margin><bottom-margin>100</bottom-margin>
      </page-margins>
    </page-layout>
  </defaults>
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1" width="300">
      <print>
        <system-layout>
          <system-margins><left-margin>100</left-margin><right-margin>100</right-margin></system-margins>
          <top-system-distance>200</top-system-distance>
        </system-layout>
        <staff-layout number="2"><staff-distance>60</staff-distance></staff-layout>
      </print>
      <attributes>
        <divisions>2</divisions>
        <key><fifths>0</fifths></key>
        <time><beats>2</beats><beat-type>4</beat-type></time>
        <staves>2</staves>
        <clef number="1"><sign>G</sign><line>2</line></clef>
        <clef number="2"><sign>F</sign><line>4</line></clef>
      </attributes>
      <sound tempo="96"/>
      <note default-x="40">
        <pitch><step>E</step><octave>5</octave></pitch>
        <duration>2</duration><voice>1</voice><type>quarter</type><staff>1</staff>
      </note>
      <note default-x="140">
        <pitch><step>G</step><octave>4</octave></pitch>
        <duration>2</duration><tie type="start"/><voice>1</voice><type>quarter</type><staff>1</staff>
      </note>
      <backup><duration>4</duration></backup>
      <note default-x="40">
        <pitch><step>C</step><octave>3</octave></pitch>
        <duration>4</duration><voice>5</voice><type>half</type><staff>2</staff>
      </note>
      <note default-x="40">
        <chord/>
        <pitch><step>E</step><octave>3</octave></pitch>
        <duration>4</duration><voice>5</voice><type>half</type><staff>2</staff>
      </note>
      <note default-x="40">
        <chord/>
        <pitch><step>G</step><octave>3</octave></pitch>
        <duration>4</duration><voice>5</voice><type>half</type><staff>2</staff>
      </note>
    </measure>
    <measure number="2" width="400">
      <note default-x="20">
        <pitch><step>G</step><octave>4</octave></pitch>
        <duration>4</duration><tie type="stop"/><voice>1</voice><type>half</type><staff>1</staff>
      </note>
      <backup><duration>4</duration></backup>
      <note>
        <rest/><duration>4</duration><voice>5</voice><staff>2</staff>
      </note>
    </measure>
    <measure number="3" width="500">
      <print new-system="yes">
        <system-layout>
          <system-margins><left-margin>80</left-margin><right-margin>120</right-margin></system-margins>
          <system-distance>100</system-distance>
        </system-layout>
        <staff-layout number="2"><staff-distance>70</staff-distance></staff-layout>
      </print>
      <direction><direction-type><octave-shift type="down" size="8"/></direction-type><staff>1</staff></direction>
      <note default-x="30">
        <pitch><step>C</step><octave>6</octave></pitch>
        <duration>4</duration><voice>1</voice><type>half</type><staff>1</staff>
      </note>
      <backup><duration>4</duration></backup>
      <note default-x="30">
        <pitch><step>A</step><alter>-1</alter><octave>2</octave></pitch>
        <duration>4</duration><voice>5</voice><type>half</type><staff>2</staff>
      </note>
    </measure>
  </part>
</score-partwise>
"""


@pytest.fixture
def page(tmp_path: Path) -> dict:
    path = tmp_path / "page.xml"
    path.write_text(SCORE)
    return parse_page([path])


def note(page: dict, name: str, measure: str) -> dict:
    return next(n for n in page["notes"] if n["name"] == name and n["measure"] == measure)


def test_sheet_size(page):
    # Both exclude the page margins Audiveris adds (width 1000 - 50 - 50),
    # not the systems' own margin estimates.
    assert page["sheet"] == {"width_tenths": 900.0, "height_tenths": 1000.0}


def test_systems(page):
    s1, s2 = page["systems"]
    # System 1: treble top line at 200, bass staff 40 + 60 below.
    assert s1["top"] == 0.2
    assert s1["bottom"] == approx(340 / 1000)
    # System 2 starts 100 below system 1's bottom.
    assert s2["top"] == approx(440 / 1000)
    assert s2["left"] == approx(80 / 900)


def test_positions(page):
    e5 = note(page, "E5", "1")
    # The treble top line is F5, so E5 sits half a space below it.
    assert e5["y"] == approx((200 + 5) / 1000)
    assert e5["x"] == approx((100 + 40 + 6) / 900)
    c3 = note(page, "C3", "1")
    # Bass staff top line is A3 at y=300; C3 is 5 diatonic steps lower.
    assert c3["y"] == approx((300 + 25) / 1000)
    g4_m2 = note(page, "G4", "2")
    assert g4_m2["x"] == approx((100 + 300 + 20 + 6) / 900)


def test_octave_shift_directions_are_ignored(page):
    # Audiveris reports written pitches and invents 8va marks, so a note sits
    # where its pitch says: C6 is two ledger lines above the treble staff.
    c6 = note(page, "C6", "3")
    assert c6["midi"] == 84
    assert c6["y"] == approx((440 - 20) / 1000)


def test_timing_and_ties(page):
    g4 = note(page, "G4", "1")
    assert g4["onset"] == 1.0
    assert g4["duration"] == 3.0  # quarter tied into a half
    cont = note(page, "G4", "2")
    assert cont["tied_from"] == g4["id"]
    assert cont["onset"] == 2.0
    assert note(page, "C6", "3")["onset"] == 4.0
    assert page["beats"] == 6.0
    assert page["tempo"] == 96.0


def test_harmony_spans_held_notes_on_both_staves(page):
    # The held C-E-G spans the bar's first half, so the harmony takes in the
    # E5 and the G4 that sound over it.
    for name in ("E5", "G4"):
        c = page["chords"][note(page, name, "1")["chord"]]
        assert c["symbol"] == "C"
        assert c["notes"] == ["C3", "E3", "G3", "G4", "E5"]
    a_flat = page["chords"][note(page, "A♭2", "3")["chord"]]
    assert a_flat["kind"] == "interval"


def test_missing_default_x_is_an_error(tmp_path):
    path = tmp_path / "page.xml"
    path.write_text(SCORE.replace('<note default-x="40">', "<note>", 1))
    with pytest.raises(LayoutError):
        parse_page([path])


def test_movement_order():
    names = [Path("a.mvt2.mxl"), Path("a.mvt10.mxl"), Path("a.mvt1.mxl")]
    assert [p.name for p in sorted(names, key=movement_order)] == ["a.mvt1.mxl", "a.mvt2.mxl", "a.mvt10.mxl"]


def test_onsets_ignore_wrong_voices(tmp_path):
    # Audiveris sometimes puts two left-hand voices into one, so backup/forward
    # timing is nonsense. Timing comes from x columns and note lengths instead:
    # a held C4 half, an E4 after a 16th rest, and 16ths above.
    score = SCORE.replace(
        SCORE[SCORE.index('      <note default-x="40">\n        <pitch><step>E</step><octave>5'):SCORE.index("    </measure>")],
        """      <note default-x="10"><rest/><duration>1</duration><voice>1</voice><type>16th</type><staff>1</staff></note>
      <note default-x="30"><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice><type>16th</type><staff>1</staff></note>
      <note default-x="50"><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice><type>16th</type><staff>1</staff></note>
      <note default-x="70"><pitch><step>E</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice><type>16th</type><staff>1</staff></note>
      <backup><duration>9</duration></backup>
      <note default-x="10"><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>5</voice><type>half</type><staff>1</staff></note>
      <note default-x="30"><pitch><step>E</step><octave>4</octave></pitch><duration>3</duration><voice>5</voice><type>eighth</type><dot/><staff>1</staff></note>
""",
    ).replace("<divisions>2</divisions>", "<divisions>4</divisions>")
    path = tmp_path / "page.xml"
    path.write_text(score)
    page = parse_page([path])
    onsets = {n["name"]: n["onset"] for n in page["notes"] if n["measure"] == "1"}
    assert onsets == {"C4": 0.0, "G4": 0.25, "E4": 0.25, "C5": 0.5, "E5": 0.75}


# Audiveris sometimes reads one system of a piano score as separate
# single-staff parts. Each part then carries dummy measures (no width, not
# printed) in the systems where the others appear, and the piano part only
# starts in system 2.
SPLIT_PARTS = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <defaults>
    <page-layout>
      <page-height>1200</page-height><page-width>1000</page-width>
      <page-margins type="both">
        <left-margin>50</left-margin><right-margin>50</right-margin>
        <top-margin>100</top-margin><bottom-margin>100</bottom-margin>
      </page-margins>
    </page-layout>
  </defaults>
  <part-list>
    <score-part id="P1"><part-name>Piano</part-name></score-part>
    <score-part id="P2"><part-name>Voice</part-name></score-part>
    <score-part id="P3"><part-name>Voice</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>2</divisions><staves>2</staves>
        <clef number="1"><sign>G</sign><line>2</line></clef>
        <clef number="2"><sign>F</sign><line>4</line></clef>
        <staff-details print-object="no"/>
      </attributes>
      <note><rest measure="yes"/><duration>4</duration><voice>1</voice><staff>1</staff></note>
    </measure>
    <measure number="2" width="500">
      <print new-system="yes">
        <system-layout>
          <system-margins><left-margin>80</left-margin><right-margin>120</right-margin></system-margins>
          <system-distance>100</system-distance>
        </system-layout>
        <staff-layout number="2"><staff-distance>70</staff-distance></staff-layout>
      </print>
      <attributes><staff-details print-object="yes"/></attributes>
      <note default-x="30">
        <pitch><step>G</step><octave>4</octave></pitch>
        <duration>4</duration><tie type="stop"/><voice>1</voice><type>half</type><staff>1</staff>
      </note>
      <backup><duration>4</duration></backup>
      <note default-x="30">
        <pitch><step>C</step><octave>3</octave></pitch>
        <duration>4</duration><voice>5</voice><type>half</type><staff>2</staff>
      </note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1" width="400">
      <print>
        <system-layout>
          <system-margins><left-margin>100</left-margin><right-margin>100</right-margin></system-margins>
          <top-system-distance>200</top-system-distance>
        </system-layout>
      </print>
      <attributes><divisions>2</divisions><clef><sign>G</sign><line>2</line></clef></attributes>
      <note default-x="40">
        <pitch><step>E</step><octave>4</octave></pitch>
        <duration>4</duration><voice>1</voice><type>half</type>
      </note>
      <note default-x="40">
        <chord/><pitch><step>G</step><octave>4</octave></pitch>
        <duration>4</duration><tie type="start"/><voice>1</voice><type>half</type>
      </note>
    </measure>
    <measure number="2">
      <print new-system="yes"/>
      <attributes><staff-details print-object="no"/></attributes>
      <note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>
    </measure>
  </part>
  <part id="P3">
    <measure number="1" width="400">
      <print>
        <staff-layout number="1"><staff-distance>60</staff-distance></staff-layout>
      </print>
      <attributes><divisions>2</divisions><clef><sign>F</sign><line>4</line></clef></attributes>
      <note default-x="40">
        <pitch><step>C</step><octave>3</octave></pitch>
        <duration>4</duration><voice>1</voice><type>half</type>
      </note>
    </measure>
    <measure number="2">
      <print new-system="yes"/>
      <attributes><staff-details print-object="no"/></attributes>
      <note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>
    </measure>
  </part>
</score-partwise>
"""


@pytest.fixture
def split_page(tmp_path: Path) -> dict:
    path = tmp_path / "split.xml"
    path.write_text(SPLIT_PARTS)
    return parse_page([path])


def test_split_parts_lay_out_each_system_from_its_printed_parts(split_page):
    s1, s2 = split_page["systems"]
    # System 1 stacks the two single-staff parts: 200 + 40 + 60 + 40.
    assert s1["top"] == 0.2
    assert s1["bottom"] == approx(340 / 1000)
    # System 2 is the piano part, 100 below.
    assert s2["top"] == approx(440 / 1000)
    c3 = [n for n in split_page["notes"] if n["name"] == "C3"]
    assert [n["measure"] for n in c3] == ["1", "2"]
    # Bass staff top line (A3) at 300 in system 1; C3 is 5 steps lower.
    assert c3[0]["y"] == approx((300 + 25) / 1000)


def test_split_parts_tie_across_parts_and_share_harmony(split_page):
    g4 = [n for n in split_page["notes"] if n["name"] == "G4"]
    assert g4[1]["tied_from"] == g4[0]["id"]
    assert g4[0]["duration"] == 4.0
    # The treble E4–G4 (part P2) and bass C3 (part P3) name one chord.
    chord = split_page["chords"][note(split_page, "E4", "1")["chord"]]
    assert chord["symbol"] == "C"


def test_clef_change_at_end_of_measure_applies_from_the_next(tmp_path: Path):
    # The piano's upper staff switches to bass clef after its G4.
    score = SPLIT_PARTS.replace(
        """<duration>4</duration><tie type="stop"/><voice>1</voice><type>half</type><staff>1</staff>
      </note>
""",
        """<duration>4</duration><tie type="stop"/><voice>1</voice><type>half</type><staff>1</staff>
      </note>
      <attributes><clef number="1"><sign>F</sign><line>4</line></clef></attributes>
""",
    )
    assert score != SPLIT_PARTS
    path = tmp_path / "clef.xml"
    path.write_text(score)
    page = parse_page([path])
    g4 = next(n for n in page["notes"] if n["name"] == "G4" and n["measure"] == "2")
    # Treble top line (F5) at 440 in system 2; G4 is 6 steps lower.
    assert g4["y"] == approx((440 + 30) / 1000)
