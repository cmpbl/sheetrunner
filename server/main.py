import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analysis import Analyzer
from config import settings
from library import Library, LibraryError, PdfInfo
from metadata import MetadataStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

library = Library(settings.library_dir)
metadata = MetadataStore(settings.metadata_path)
analyzer = Analyzer(
    library,
    settings.analysis_dir,
    settings.audiveris,
    settings.audiveris_timeout_seconds,
    settings.analysis_workers,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    analyzer.start()
    yield


# API docs stay off unless DEBUG is set.
app = FastAPI(
    title="sheetrunner",
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response


# --- Pieces -------------------------------------------------------------

def _piece(info: PdfInfo) -> dict:
    return {
        "name": info.name,
        **metadata.get(info.name),
        "size": info.size,
        "pages": info.pages,
        "modified": info.mtime,
        "analysis": analyzer.status(info.sha256),
    }


def _info_or_404(name: str) -> PdfInfo:
    try:
        return library.info(name)
    except (FileNotFoundError, LibraryError):
        raise HTTPException(status_code=404, detail="Piece not found")


@app.get("/api/status")
def service_status() -> dict:
    return {"note_recognition": analyzer.enabled}


@app.get("/api/pieces")
def list_pieces() -> list[dict]:
    return [_piece(i) for i in library.list()]


@app.post("/api/pieces", status_code=201)
async def upload_piece(file: UploadFile) -> dict:
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"PDF is larger than {settings.max_upload_mb} MB")
    try:
        info = library.add(file.filename or "", data)
    except FileExistsError:
        raise HTTPException(status_code=409, detail="A piece with that filename already exists")
    except LibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if analyzer.status(info.sha256)["state"] == "pending":
        analyzer.enqueue(info.sha256, info.pages)
    return _piece(info)


class PieceUpdate(BaseModel):
    composer: str | None = Field(default=None, max_length=200)
    arranger: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    starred: bool | None = None
    filename: str | None = Field(default=None, min_length=5, max_length=200)


@app.patch("/api/pieces/{name}")
def update_piece(name: str, body: PieceUpdate) -> dict:
    _info_or_404(name)
    changes = body.model_dump(exclude_unset=True)
    for key in ("composer", "arranger", "title"):
        if key in changes:
            if changes[key] is None:
                raise HTTPException(status_code=400, detail=f"{key} cannot be null")
            changes[key] = changes[key].strip()
    if changes.get("title") == "":
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    if "starred" in changes and changes["starred"] is None:
        raise HTTPException(status_code=400, detail="starred cannot be null")

    new_name = changes.pop("filename", None)
    if new_name is not None and new_name.strip() != name:
        try:
            renamed = library.rename(name, new_name.strip())
        except FileExistsError:
            raise HTTPException(status_code=409, detail="A piece with that filename already exists")
        except LibraryError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        metadata.rename(name, renamed.name)
        name = renamed.name
    if changes:
        metadata.update(name, changes)
    return _piece(library.info(name))


@app.delete("/api/pieces/{name}")
def delete_piece(name: str) -> dict:
    info = _info_or_404(name)
    library.remove(name)
    metadata.remove(name)
    analyzer.forget(info.sha256)
    return {"deleted": name}


@app.get("/api/pieces/{name}/pdf")
def piece_pdf(name: str) -> FileResponse:
    _info_or_404(name)
    return FileResponse(library.path_for(name), media_type="application/pdf")


@app.get("/api/pieces/{name}/analysis")
def piece_analysis(name: str) -> dict:
    info = _info_or_404(name)
    # The viewer polls this while a piece is open: read that piece next.
    analyzer.prioritize(info.sha256)
    return {
        **analyzer.status(info.sha256),
        "pages": analyzer.pages(info.sha256, info.pages),
    }


@app.post("/api/pieces/{name}/reanalyze")
def reanalyze_piece(name: str) -> dict:
    info = _info_or_404(name)
    if not analyzer.enabled:
        raise HTTPException(status_code=409, detail="Note recognition is not configured")
    analyzer.enqueue(info.sha256, info.pages, reset=True)
    return _piece(info)


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


# --- Static SPA serving -------------------------------------------------
# Serves a built client (client/dist), so one process runs the whole app.
_DIST = Path(__file__).resolve().parent.parent / "client" / "dist"

if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/")
    def root_index() -> FileResponse:
        return FileResponse(_DIST / "index.html")

    @app.get("/{path:path}")
    def spa_fallback(path: str) -> FileResponse:
        candidate = (_DIST / path).resolve()
        if candidate.is_file() and _DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=True)
