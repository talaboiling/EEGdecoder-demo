"""EDF -> filtered 200 Hz bipolar windows, matching LaBraM's preprocessing
(band-pass 0.1-75 Hz, notch 50 Hz, resample to 200 Hz, unit µV)."""
from dataclasses import dataclass
from fractions import Fraction

import mne
import numpy as np
from scipy.signal import resample_poly

from .config import settings
from .montage import to_bipolar, to_mono


@dataclass
class Record:
    x: np.ndarray  # [16, n] bipolar µV at settings.fs (display, heuristic)
    mono: np.ndarray | None  # [19, n] referential µV (LaBraM input) or None if leads are missing
    fs_in: float
    duration_s: float
    warnings: list[str]


def load_edf(path: str) -> Record:
    raw = mne.io.read_raw_edf(path, preload=True, verbose="ERROR")
    fs = float(raw.info["sfreq"])
    picks = mne.pick_types(raw.info, eeg=True, exclude=[]) if len(raw.ch_names) else []
    names = [raw.ch_names[i] for i in picks] or raw.ch_names
    data = raw.get_data(picks=names) * 1e6  # V -> µV
    x = to_bipolar(data, names)
    m = to_mono(data, names)
    both = x if m is None else np.concatenate([x, m])
    y, fs_in, dur, warn = _clean(both, fs)
    if m is None:
        warn.append("referential 10-20 leads missing: model input unavailable")
    return Record(y[:16], None if m is None else y[16:], fs_in, dur, warn)


def _clean(x: np.ndarray, fs: float) -> tuple[np.ndarray, float, float, list[str]]:
    warn: list[str] = []
    if fs < 100:
        raise ValueError(f"Sampling rate {fs:g} Hz is too low (need >= 100 Hz)")
    x = x.astype(np.float64)
    hi = min(75.0, fs / 2 - 1)
    x = mne.filter.filter_data(x, fs, 0.1, hi, verbose="ERROR")
    notch = np.arange(50, fs / 2 - 1, 50)
    if len(notch):
        x = mne.filter.notch_filter(x, fs, notch, verbose="ERROR")
    r = Fraction(settings.fs / fs).limit_denominator(1000)
    if r != 1:
        x = resample_poly(x, r.numerator, r.denominator, axis=-1)
    flat = np.where(x[:16].std(axis=1) < 0.5)[0]
    if len(flat):
        warn.append(f"flat leads: {', '.join(map(str, flat.tolist()))}")
    return x.astype(np.float32), fs, x.shape[1] / settings.fs, warn


def windows(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """[16, n] -> ([n_win, 16, win], start seconds)."""
    w, h = settings.window_s * settings.fs, settings.hop_s * settings.fs
    if x.shape[1] < w:
        x = np.pad(x, ((0, 0), (0, w - x.shape[1])))
    starts = np.arange(0, x.shape[1] - w + 1, h)
    return np.stack([x[:, s:s + w] for s in starts]), starts / settings.fs
