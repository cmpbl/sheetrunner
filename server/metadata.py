"""
Per-piece details the user edits: composer, arranger, title and a star.

Stored as one JSON file keyed by PDF filename. A piece seen for the first
time gets details read from its filename: "Composer - Title.pdf" fills both,
anything else becomes the title.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

FIELDS = ("composer", "arranger", "title", "starred")


def details_from_filename(name: str) -> dict:
    stem = name[:-4]
    composer, sep, title = stem.partition(" - ")
    if sep and composer.strip() and title.strip():
        return {"composer": composer.strip(), "arranger": "", "title": title.strip(), "starred": False}
    return {"composer": "", "arranger": "", "title": stem, "starred": False}


class MetadataStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False))
        tmp.replace(self.path)

    def get(self, name: str) -> dict:
        with self._lock:
            if name not in self._data:
                self._data[name] = details_from_filename(name)
                self._save()
            return dict(self._data[name])

    def update(self, name: str, changes: dict) -> dict:
        unknown = set(changes) - set(FIELDS)
        if unknown:
            raise ValueError(f"Unknown fields: {', '.join(sorted(unknown))}")
        with self._lock:
            current = self._data.get(name) or details_from_filename(name)
            current.update(changes)
            self._data[name] = current
            self._save()
            return dict(current)

    def rename(self, old: str, new: str) -> None:
        with self._lock:
            if old in self._data:
                self._data[new] = self._data.pop(old)
                self._save()

    def remove(self, name: str) -> None:
        with self._lock:
            if self._data.pop(name, None) is not None:
                self._save()
