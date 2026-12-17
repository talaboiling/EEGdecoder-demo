"""Channel naming and the 16-lead longitudinal bipolar montage (double banana)."""
import re

import numpy as np

# 19 referential electrodes fed to LaBraM, in LaBraM's own names (the TUAB/TUEV fine-tuning used T3-T6).
# LaBraM's channel embedding has 128 slots; its bipolar names ("FP1-F7"…) sit past that, so the model
# gets referential leads and the bipolar montage is used only for display and the heuristic backend.
MONO = ["FP1", "FP2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2", "F7", "F8", "T7", "T8", "P7", "P8", "FZ", "CZ", "PZ"]

# Longitudinal bipolar montage (double banana), modern 10-20 names.
BIPOLAR = [
    ("FP1", "F7"), ("F7", "T7"), ("T7", "P7"), ("P7", "O1"),
    ("FP2", "F8"), ("F8", "T8"), ("T8", "P8"), ("P8", "O2"),
    ("FP1", "F3"), ("F3", "C3"), ("C3", "P3"), ("P3", "O1"),
    ("FP2", "F4"), ("F4", "C4"), ("C4", "P4"), ("P4", "O2"),
]
_ALIAS = {"T3": "T7", "T4": "T8", "T5": "P7", "T6": "P8"}
_OLD = {v: k for k, v in _ALIAS.items()}
MODEL_NAMES = [_OLD.get(e, e) for e in MONO]
_REF = re.compile(r"-(REF|LE|AVG|AR|A1|A2|M1|M2|CZ)$")


def _disp(e: str) -> str:
    e = _OLD.get(e, e)
    return e[0] + e[1:].lower() if e.startswith("FP") else e


DISPLAY_NAMES = [f"{_disp(a)}–{_disp(b)}" for a, b in BIPOLAR]  # as in the web app


def electrode(name: str) -> str:
    n = name.upper().replace("EEG", "").replace(" ", "").strip("-_")
    return _ALIAS.get(n, n)


def parse(name: str) -> tuple[str, str | None]:
    """'EEG FP1-REF' -> ('FP1', None); 'FP1-F7' -> ('FP1', 'F7'); 'T3' -> ('T7', None)."""
    n = name.upper().replace("EEG", "").replace(" ", "")
    n = _REF.sub("", n)
    if "-" in n:
        a, b = n.split("-", 1)
        return electrode(a), electrode(b)
    return electrode(n), None


def _index(names: list[str]) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    mono: dict[str, int] = {}
    bip: dict[tuple[str, str], int] = {}
    for i, nm in enumerate(names):
        a, b = parse(nm)
        if b is None:
            mono.setdefault(a, i)
        else:
            bip.setdefault((a, b), i)
    return mono, bip


def to_mono(data: np.ndarray, names: list[str]) -> np.ndarray | None:
    """[19, samples] referential leads in MONO order, or None if the file lacks any of them."""
    mono, _ = _index(names)
    if not all(e in mono for e in MONO):
        return None
    return np.stack([data[mono[e]] for e in MONO])


def to_bipolar(data: np.ndarray, names: list[str]) -> np.ndarray:
    """data: [channels, samples] in µV. Returns [16, samples] or raises ValueError."""
    mono, bip = _index(names)
    out, missing = [], []
    for a, b in BIPOLAR:
        if (a, b) in bip:
            out.append(data[bip[(a, b)]])
        elif a in mono and b in mono:
            out.append(data[mono[a]] - data[mono[b]])
        else:
            missing.append(f"{a}-{b}")
    if missing:
        raise ValueError("Cannot build montage, missing leads: " + ", ".join(missing))
    return np.stack(out)
