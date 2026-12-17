"""FastAPI app. Run: uvicorn eegserver.app:app --port 8000"""
import os
import tempfile

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .backends import load_backend
from .config import settings
from .events import merge
from .montage import DISPLAY_NAMES
from .preprocess import load_edf, windows

app = FastAPI(title="EEG analysis server", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"])
backend = load_backend()


@app.get("/health")
def health():
    return {"ok": True, "model": backend.name, "version": backend.version, "classes": backend.classes}


def _analyze(path: str) -> dict:
    rec = load_edf(path)
    w, starts = windows(rec.x)
    wm = windows(rec.mono)[0] if rec.mono is not None else None
    probs = backend.predict(w, wm)
    return {
        "model": {"name": backend.name, "version": backend.version, "classes": backend.classes},
        "record": {"duration_s": round(rec.duration_s, 1), "fs_in": rec.fs_in, "fs_model": settings.fs, "channels": DISPLAY_NAMES},
        "windows": {"start_s": starts.round(1).tolist(), "probs": probs.round(3).tolist()},
        "events": merge(rec.x, starts, probs, backend.classes),
        "warnings": rec.warnings,
    }


@app.post("/analyze")
async def analyze(file: UploadFile):
    if not (file.filename or "").lower().endswith((".edf", ".bdf")):
        raise HTTPException(415, "Upload an .edf or .bdf file")
    limit = settings.max_upload_mb * 1024 * 1024
    fd, path = tempfile.mkstemp(suffix=os.path.splitext(file.filename)[1])
    try:
        size = 0
        with os.fdopen(fd, "wb") as f:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
                f.write(chunk)
        try:
            return await run_in_threadpool(_analyze, path)
        except ValueError as e:  # montage / sampling-rate problems
            raise HTTPException(422, str(e))
    finally:
        os.remove(path)  # the recording is never kept on the server
