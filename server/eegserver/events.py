"""Window probabilities -> merged events with confidence, leads and a signal preview."""
import numpy as np
from scipy.signal import resample_poly

from .config import settings
from .montage import DISPLAY_NAMES


def merge(x: np.ndarray, starts: np.ndarray, probs: np.ndarray, classes: list[str]) -> list[dict]:
    win, hop, fs = settings.window_s, settings.hop_s, settings.fs
    top = probs.argmax(1)
    events: list[dict] = []
    for c, name in enumerate(classes):
        if name == "background":
            continue
        on = (top == c) & (probs[:, c] >= settings.threshold)
        i = 0
        while i < len(on):
            if not on[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(on) and on[j + 1] and starts[j + 1] - starts[j] <= hop:
                j += 1
            s, e = float(starts[i]), float(starts[j] + win)
            if e - s >= settings.min_event_s:
                seg = x[:, int(s * fs):int(e * fs)]
                ll = np.abs(np.diff(seg, axis=-1)).mean(-1)
                base = np.abs(np.diff(x, axis=-1)).mean(-1) + 1e-6
                lead = np.argsort(-(ll / base))[:3]
                events.append({
                    "start": round(s, 1), "end": round(e, 1), "type": name,
                    "conf": round(float(probs[i:j + 1, c].max()), 3),
                    "channels": [DISPLAY_NAMES[k] for k in lead],
                    "preview": preview(x, s),
                })
            i = j + 1
    return sorted(events, key=lambda ev: ev["start"])


def preview(x: np.ndarray, t0: float) -> dict:
    """10 s of all leads at PREVIEW_FS for the web viewer (ints, µV)."""
    fs, pf = settings.fs, settings.preview_fs
    a = int(t0 * fs)
    seg = x[:, a:a + 10 * fs]
    if seg.shape[1] < 10 * fs:
        seg = np.pad(seg, ((0, 0), (0, 10 * fs - seg.shape[1])))
    seg = resample_poly(seg, pf, fs, axis=-1)
    return {"t0": round(t0, 1), "fs": pf, "data": np.round(seg).astype(int).tolist()}
