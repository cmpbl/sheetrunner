"""
Recompute the harmony data in note-recognition results already on disk,
without running Audiveris again. Run after changing harmony.py:

    cd server && env/bin/python -m scripts.recompute_harmony
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings  # noqa: E402
from harmony import assign_harmonies  # noqa: E402


def main() -> None:
    pages = sorted(settings.analysis_dir.glob("*/page-*.json"))
    updated = 0
    for path in pages:
        page = json.loads(path.read_text())
        if page["outcome"] != "ok":
            continue
        page["chords"] = assign_harmonies(page["notes"])
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(page))
        tmp.replace(path)
        updated += 1
    print(f"recomputed harmony on {updated} of {len(pages)} pages")


if __name__ == "__main__":
    main()
