from chords import Pitch, describe


def p(name: str) -> Pitch:
    """'Eb4' -> Pitch('E', -1, 4)."""
    step, rest = name[0], name[1:]
    alter = 0
    while rest and rest[0] in "#b":
        alter += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    return Pitch(step, alter, int(rest))


def test_note_names():
    assert p("C4").midi == 60
    assert p("Eb4").name == "E♭4"
    assert p("F#5").midi == 78
    assert p("B#3").midi == 60


def test_single_pitch_class_is_not_a_chord():
    assert describe([p("C4")]) is None
    assert describe([p("C3"), p("C4")]) is None


def test_interval():
    d = describe([p("C4"), p("E4")])
    assert d["kind"] == "interval"
    assert d["name"] == "major 3rd"


def test_root_position_triads():
    assert describe([p("C4"), p("E4"), p("G4")])["symbol"] == "C"
    assert describe([p("A3"), p("C4"), p("E4")])["symbol"] == "Am"
    assert describe([p("B3"), p("D4"), p("F4")])["symbol"] == "Bdim"


def test_inversion_and_spelling():
    d = describe([p("B2"), p("G3"), p("D4"), p("F4")])
    assert d["symbol"] == "G7/B"
    assert d["name"] == "G dominant 7th, first inversion"
    d = describe([p("Bb3"), p("Eb4"), p("G4")])
    assert d["symbol"] == "E♭/B♭"
    assert d["name"] == "E♭ major, second inversion"


def test_bass_breaks_ties():
    # C6 and Am7 share pitch classes; the bass decides.
    assert describe([p("C3"), p("E3"), p("G3"), p("A3")])["symbol"] == "C6"
    assert describe([p("A2"), p("C3"), p("E3"), p("G3")])["symbol"] == "Am7"


def test_unrecognised():
    assert describe([p("C4"), p("C#4"), p("D4")])["kind"] == "cluster"
