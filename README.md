# sheetrunner

A sheet music library for PDFs, made for reading on an iPad. Tap any note to
hear it and see its name and chord; hold and drag across a passage to play it.

- **Library**: upload PDFs, then edit composer, arranger and title, star
  favourites, and search. A file named `Composer - Title.pdf` fills those in.
- **Viewer**: one page in portrait, two in landscape. Swipe, tap the edges or
  use the arrow keys (or a Bluetooth page-turner pedal) to turn pages.
- **Tap a note** to see its name (`E♭4`) and the chord it belongs to
  (`G7/B`, "G dominant 7th, first inversion").
- **Hold and drag** to select a passage and play it back, with adjustable tempo
  and a choice of piano sounds. **Space** replays.

Three public-domain scores from the [Mutopia Project](https://www.mutopiaproject.org)
are included in `examples/`.

## Run it

```bash
docker compose up --build
```

Open http://localhost:8080. Your library is kept in `data/`.

There is no sign-in: it's meant to run on your own machine, and it only
listens on localhost. On Apple Silicon the image runs under emulation, since
Audiveris is published for x86_64 only, so note recognition is slower.

## How it works

Each PDF is read page by page with [Audiveris](https://github.com/Audiveris/audiveris),
an optical music recognition engine. Its MusicXML output includes where each note
sits on the page, so tapping the PDF can find the note under your finger
(`server/musicxml_layout.py`). Chords are named from the notes sounding together
(`server/harmony.py`, `server/chords.py`).

Recognition works well on clean engraved scores and poorly on photos,
rough scans and handwriting. Expect around 15–30 seconds per page. Pages it
can't read still display.

Playback runs in the browser with Web Audio, using samples of the
[Salamander Grand Piano](https://archive.org/details/SalamanderGrandPianoV3).

## Development

Needs Python 3.11+, Node 20+ and, for note recognition, Audiveris.

```bash
cp .env.example .env               # optional settings, e.g. AUDIVERIS_CMD
cd server && python3.11 -m venv env && env/bin/pip install -r requirements.txt -r requirements-dev.txt
cd ../client && npm install
cd .. && ./run.sh                  # API on :5187, app on :5176
```

Tests: `cd server && env/bin/pytest`.

## Licenses

sheetrunner is MIT licensed (see `LICENSE`). The piano samples are by
Alexander Holm, CC BY 3.0 (`client/public/samples/salamander/LICENSE.txt`).
Audiveris is AGPL-3.0; the Docker build downloads it, and it is not included
in this repository. The example scores are public domain.
