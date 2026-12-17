"""Build LaBraM fine-tuning windows from EDF files + labels exported by the web app.

manifest.csv columns: edf,labels,patient
  edf     path to the recording
  labels  path to labels-*.json from the app's "Export JSON" (status/type/start/end)
  patient pseudonymous patient id (split is done by patient, never by window)

Output: OUT/{train,val,test}/*.pkl, each {"signal": float32[19, win*200] µV (referential, MODEL_NAMES order), "label": int}
Run from server/:  python -m finetune.make_windows manifest.csv data/windows
"""
import argparse
import csv
import json
import os
import pickle
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from eegserver.config import settings  # noqa: E402
from eegserver.preprocess import load_edf, windows  # noqa: E402

PRIORITY = ["seizure", "spikewave", "artifact", "postictal", "other"]  # first wins on overlap


def window_labels(starts, labels, classes, min_overlap=2.0):
    keep = [lb for lb in labels if lb["status"] != "rejected" and lb["type"] in classes]
    y = []
    for s in starts:
        e = s + settings.window_s
        hits = [lb["type"] for lb in keep if min(e, lb["end"]) - max(s, lb["start"]) >= min_overlap]
        hits.sort(key=lambda t: PRIORITY.index(t) if t in PRIORITY else 99)
        y.append(classes.index(hits[0]) if hits else classes.index("background"))
    return y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("out")
    ap.add_argument("--val", type=float, default=0.15)
    ap.add_argument("--test", type=float, default=0.15)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    classes = settings.classes
    rows = list(csv.DictReader(open(a.manifest, newline="", encoding="utf-8")))
    pts = sorted({r["patient"] for r in rows})
    random.Random(a.seed).shuffle(pts)
    n_te, n_va = round(len(pts) * a.test), round(len(pts) * a.val)
    split = {p: "test" for p in pts[:n_te]} | {p: "val" for p in pts[n_te:n_te + n_va]} | {p: "train" for p in pts[n_te + n_va:]}
    counts: dict[str, list[int]] = {k: [0] * len(classes) for k in ("train", "val", "test")}
    for i, r in enumerate(rows):
        rec = load_edf(r["edf"])
        if rec.mono is None:
            print("skip (no referential 10-20 leads):", r["edf"])
            continue
        w, starts = windows(rec.mono)
        labels = json.load(open(r["labels"], encoding="utf-8"))["labels"]
        y = window_labels(starts, labels, classes)
        d = os.path.join(a.out, split[r["patient"]])
        os.makedirs(d, exist_ok=True)
        for k, (sig, lab) in enumerate(zip(w, y)):
            with open(os.path.join(d, f"{i:04d}_{k:05d}.pkl"), "wb") as f:
                pickle.dump({"signal": sig.astype(np.float32), "label": lab}, f)
            counts[split[r["patient"]]][lab] += 1
    print("classes:", classes)
    for k, v in counts.items():
        print(f"{k:5s}", v)


if __name__ == "__main__":
    main()
