import os
from dataclasses import dataclass, field


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    backend: str = os.getenv("MODEL_BACKEND", "heuristic")  # heuristic | labram
    labram_repo: str = os.getenv("LABRAM_REPO", "../LaBraM")
    labram_ckpt: str = os.getenv("LABRAM_CKPT", "")  # fine-tuned checkpoint (.pth)
    classes: list[str] = field(default_factory=lambda: _list("CLASSES", "background,seizure,artifact"))
    fs: int = 200  # LaBraM input rate
    window_s: int = int(os.getenv("WINDOW_S", "10"))  # <= 16 s for LaBraM
    hop_s: int = int(os.getenv("HOP_S", "5"))
    threshold: float = float(os.getenv("THRESHOLD", "0.5"))
    min_event_s: float = float(os.getenv("MIN_EVENT_S", "10"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "2048"))
    preview_fs: int = int(os.getenv("PREVIEW_FS", "128"))
    cors_origins: list[str] = field(default_factory=lambda: _list("CORS_ORIGINS", "http://localhost:5173,http://localhost:4173"))


settings = Settings()
