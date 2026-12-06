"""
The PDF library: a flat directory of .pdf files.

Pieces are identified by filename, so PDFs can also be dropped into the
directory directly (e.g. with rsync). Analysis results are keyed by the
file's SHA-256, so renaming a file keeps its analysis.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


class LibraryError(Exception):
    pass


@dataclass(frozen=True)
class PdfInfo:
    name: str
    size: int
    mtime: float
    sha256: str
    pages: int


_UNSAFE = re.compile(r"[\x00-\x1f/\\]")


def clean_filename(raw: str) -> str:
    name = _UNSAFE.sub("", Path(raw).name).strip()
    if not name.lower().endswith(".pdf") or name.startswith(".") or len(name) <= 4:
        raise LibraryError("Filename must end in .pdf")
    if len(name.encode("utf-8")) > 200:
        raise LibraryError("Filename is too long")
    return name


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, PdfInfo] = {}
        self._lock = threading.Lock()

    def path_for(self, name: str) -> Path:
        """Resolve a piece name to its file, refusing anything outside the library."""
        if name != Path(name).name or not name.lower().endswith(".pdf"):
            raise LibraryError("Invalid piece name")
        path = self.root / name
        if not path.is_file():
            raise FileNotFoundError(name)
        return path

    def info(self, name: str) -> PdfInfo:
        path = self.path_for(name)
        stat = path.stat()
        with self._lock:
            cached = self._cache.get(name)
            if cached and cached.mtime == stat.st_mtime and cached.size == stat.st_size:
                return cached
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        pages = len(PdfReader(path).pages)
        info = PdfInfo(name=name, size=stat.st_size, mtime=stat.st_mtime, sha256=digest, pages=pages)
        with self._lock:
            self._cache[name] = info
        return info

    def list(self) -> list[PdfInfo]:
        names = sorted(
            (p.name for p in self.root.iterdir() if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.startswith(".")),
            key=str.lower,
        )
        return [self.info(n) for n in names]

    def add(self, raw_name: str, data: bytes) -> PdfInfo:
        name = clean_filename(raw_name)
        if not data.startswith(b"%PDF-"):
            raise LibraryError("File is not a PDF")
        target = self.root / name
        if target.exists():
            raise FileExistsError(name)
        tmp = self.root / f".upload-{name}"
        tmp.write_bytes(data)
        try:
            PdfReader(tmp).pages  # reject PDFs pypdf cannot open
        except Exception as exc:
            tmp.unlink()
            raise LibraryError(f"Could not read PDF: {exc}") from exc
        tmp.rename(target)
        return self.info(name)

    def rename(self, name: str, raw_new: str) -> PdfInfo:
        new = clean_filename(raw_new)
        source = self.path_for(name)
        target = self.root / new
        if target.exists() and new.lower() != name.lower():
            raise FileExistsError(new)
        source.rename(target)
        with self._lock:
            self._cache.pop(name, None)
        return self.info(new)

    def remove(self, name: str) -> PdfInfo:
        info = self.info(name)
        self.path_for(name).unlink()
        with self._lock:
            self._cache.pop(name, None)
        return info

    def hashes(self) -> set[str]:
        return {i.sha256 for i in self.list()}
