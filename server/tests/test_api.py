"""End-to-end test with the heuristic backend and a synthetic 19-lead EDF."""
import os
import sys

import numpy as np
from scipy.signal import lfilter
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from eegserver.app import app  # noqa: E402
from finetune.make_windows import window_labels  # noqa: E402

LEADS = ["Fp1", "Fp2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2", "F7", "F8", "T3", "T4", "T5", "T6", "Fz", "Cz", "Pz"]


def write_edf(path, data, fs, labels):
    """Minimal EDF writer (µV, int16). data: [ch, n]."""
    n_ch, n = data.shape
    rec = int(fs)  # 1-s records
    n_rec = n // rec
    pmin, pmax = -3000.0, 3000.0
    dig = np.clip(np.round((data[:, :n_rec * rec] - pmin) / (pmax - pmin) * 65535 - 32768), -32768, 32767).astype("<i2")

    def f(s, w):
        return str(s)[:w].ljust(w).encode("ascii")
    h = f("0", 8) + f("X X X X", 80) + f("Startdate X X X X", 80) + f("01.01.25", 8) + f("00.00.00", 8)
    h += f(256 * (n_ch + 1), 8) + f("", 44) + f(n_rec, 8) + f(1, 8) + f(n_ch, 4)
    for field, w in [(labels, 16), (["AgAgCl"] * n_ch, 80), (["uV"] * n_ch, 8), ([pmin] * n_ch, 8), ([pmax] * n_ch, 8),
                     ([-32768] * n_ch, 8), ([32767] * n_ch, 8), ([""] * n_ch, 80), ([rec] * n_ch, 8), ([""] * n_ch, 32)]:
        h += b"".join(f(v, w) for v in field)
    with open(path, "wb") as fh:
        fh.write(h)
        for r in range(n_rec):
            fh.write(dig[:, r * rec:(r + 1) * rec].tobytes())


def background(rng, fs, dur):
    """Independent red (1/f-like) noise per electrode, ~10 µV."""
    return lfilter([1], [1, -0.95], rng.normal(0, 3, (len(LEADS), dur * fs)), axis=1)


def make(tmp_path, fs=256, dur=300, sz=(120, 160)):
    rng = np.random.default_rng(0)
    t = np.arange(dur * fs) / fs
    x = background(rng, fs, dur)
    a, b = (np.array(sz) * fs).astype(int)
    t4 = LEADS.index("T4")  # focal right temporal: phase reversal in F8-T4 / T4-T6
    x[t4, a:b] += 150 * np.sign(np.sin(2 * np.pi * 5 * t[a:b]))  # rhythmic sharp discharge
    p = tmp_path / "rec.edf"
    write_edf(p, x, fs, LEADS)
    return p


def test_health():
    r = TestClient(app).get("/health")
    assert r.status_code == 200 and r.json()["model"] == "heuristic"


def test_analyze_finds_seizure(tmp_path):
    p = make(tmp_path)
    r = TestClient(app).post("/analyze", files={"file": ("rec.edf", open(p, "rb"), "application/octet-stream")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert abs(j["record"]["duration_s"] - 300) < 1
    sz = [e for e in j["events"] if e["type"] == "seizure"]
    assert sz and sz[0]["start"] <= 125 and sz[0]["end"] >= 155
    assert {"F8–T4", "T4–T6"} <= set(sz[0]["channels"])
    pv = sz[0]["preview"]
    assert len(pv["data"]) == 16 and len(pv["data"][0]) == 10 * pv["fs"]


def test_emg_artifact(tmp_path):
    rng = np.random.default_rng(1)
    fs, dur = 256, 300
    x = background(rng, fs, dur)
    a, b = 60 * fs, 90 * fs
    x[:, a:b] += rng.normal(0, 8, (len(LEADS), b - a))  # broadband muscle burst
    p = tmp_path / "emg.edf"
    write_edf(p, x, fs, LEADS)
    j = TestClient(app).post("/analyze", files={"file": ("emg.edf", open(p, "rb"), "application/octet-stream")}).json()
    assert any(e["type"] == "artifact" and e["start"] <= 65 and e["end"] >= 85 for e in j["events"])
    assert not any(e["type"] == "seizure" for e in j["events"])


def test_rejects_wrong_type():
    r = TestClient(app).post("/analyze", files={"file": ("a.txt", b"x", "text/plain")})
    assert r.status_code == 415


def test_missing_leads(tmp_path):
    p = tmp_path / "few.edf"
    write_edf(p, np.zeros((2, 256 * 20)), 256, ["Fp1", "F7"])
    r = TestClient(app).post("/analyze", files={"file": ("few.edf", open(p, "rb"), "application/octet-stream")})
    assert r.status_code == 422 and "missing" in r.json()["detail"]


def test_window_labels():
    labels = [{"status": "accepted", "type": "seizure", "start": 100, "end": 140},
              {"status": "rejected", "type": "seizure", "start": 200, "end": 240},
              {"status": "edited", "type": "artifact", "start": 300, "end": 305}]
    y = window_labels(np.array([95.0, 120.0, 210.0, 298.0]), labels, ["background", "seizure", "artifact"])
    assert y == [1, 1, 0, 2]


def test_mono_leads(tmp_path):
    from eegserver.preprocess import load_edf
    rec = load_edf(str(make(tmp_path)))
    assert rec.mono is not None and rec.mono.shape[0] == 19 and rec.x.shape[0] == 16
