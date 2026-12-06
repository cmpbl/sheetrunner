from chords import Pitch
from harmony import assign_harmonies


def n(id, name, midi, onset, duration, tied_from=None):
    return {"id": id, "name": name, "midi": midi, "part": 0, "onset": onset,
            "duration": duration, "grace": False, "tied_from": tied_from}


def test_same_harmony_in_two_bars_highlights_its_own_bar():
    # Bar 1: C3 whole note tied into bar 2, under four E-G chords.
    # Bar 2: the tie's second half under two more E-G chords.
    notes = [n(0, "C3", 48, 0, 8)]  # first half of the tie carries the full tied length
    i = 1
    for beat in range(4):
        notes += [n(i, "E4", 64, beat, 1), n(i + 1, "G4", 67, beat, 1)]
        i += 2
    notes.append(n(i, "C3", 48, 4, 4, tied_from=0))
    cont = i
    i += 1
    for beat in (4, 5):
        notes += [n(i, "E4", 64, beat, 1), n(i + 1, "G4", 67, beat, 1)]
        i += 2

    chords = assign_harmonies(notes)
    first_bar = chords[notes[0]["chord"]]
    second_bar = chords[notes[cont]["chord"]]
    assert first_bar["symbol"] == second_bar["symbol"] == "C"
    assert set(first_bar["note_ids"]) == set(range(0, 9))
    assert set(second_bar["note_ids"]) == set(range(cont, i))


def test_pitch_name_round_trip():
    for p in (Pitch("E", -1, 4), Pitch("C", 0, -1), Pitch("F", 2, 5), Pitch("B", -2, 3), Pitch("G", 1, 6)):
        assert Pitch.from_name(p.name) == p
