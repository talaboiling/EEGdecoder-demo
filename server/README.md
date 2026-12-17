# EEG analysis server

FastAPI service for the web app's **Labelling** mode. It takes an EDF file and returns suggested events
(seizure / artifact …) with confidence, leads and a 10 s signal preview. The recording is deleted
right after analysis.

```
browser (EDF) ──POST /analyze──▶ EDF → 16-lead bipolar montage → 0.1–75 Hz, notch 50 Hz, 200 Hz, µV
                                 → 10 s windows (5 s hop) → model → merge windows → events JSON
```

Backends (`MODEL_BACKEND`):

| Value | What it is |
|---|---|
| `heuristic` (default) | Placeholder rules (line length + high-frequency share). No ML, so the API works before a model exists |
| `labram` | LaBraM fine-tuned on your labels |

## Run

```bash
cd server
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                                   # 7 tests, heuristic backend
CORS_ORIGINS=http://localhost:5173 uvicorn eegserver.app:app --port 8000
```

In the web app: Results → **Разметка** → **Модель (сервер)** → server URL, EDF file → **Анализировать**.
Set the default URL at build time with `VITE_EEG_API=https://…`.

### API

`GET /health` → `{ model, version, classes }`

`POST /analyze` (multipart, field `file`, `.edf`/`.bdf`) →

```json
{
  "model":   { "name": "labram", "version": "ft_eeg.pth", "classes": ["background", "seizure", "artifact"] },
  "record":  { "duration_s": 2625.0, "fs_in": 512, "fs_model": 200, "channels": ["Fp1–F7", "…"] },
  "windows": { "start_s": [0, 5, …], "probs": [[0.97, 0.02, 0.01], …] },
  "events":  [{ "start": 1140, "end": 1215, "type": "seizure", "conf": 0.93,
                "channels": ["F8–T4", "T4–T6", "Fp2–F8"], "preview": { "t0": 1140, "fs": 128, "data": [[…16 leads…]] } }],
  "warnings": []
}
```

Errors: `415` wrong file type, `413` too large, `422` montage cannot be built (missing leads) or sampling rate < 100 Hz.

### Settings (environment)

| Variable | Default | |
|---|---|---|
| `MODEL_BACKEND` | `heuristic` | `heuristic` or `labram` |
| `LABRAM_REPO` | `../LaBraM` | clone of github.com/935963004/LaBraM |
| `LABRAM_CKPT` | — | **fine-tuned** checkpoint |
| `CLASSES` | `background,seizure,artifact` | same order as in fine-tuning; 2 classes = binary head |
| `WINDOW_S` / `HOP_S` | `10` / `5` | LaBraM accepts ≤ 16 s |
| `THRESHOLD` / `MIN_EVENT_S` | `0.5` / `10` | event detection |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:4173` | origins of the web app |
| `MAX_UPLOAD_MB` | `2048` | |

Input: any EDF with 10–20 electrodes, referential (`EEG FP1-REF`, `Fp1`, `T3`/`T7` …) or already bipolar
(`FP1-F7`, CHB-MIT style). The 16-lead bipolar montage is used for display and the heuristic backend.
**LaBraM gets the 19 referential leads** (`FP1 FP2 F3 F4 C3 C4 P3 P4 O1 O2 F7 F8 T3 T4 T5 T6 FZ CZ PZ`,
the names the authors used for TUAB/TUEV): its channel embedding has 128 slots and the bipolar names in its
`standard_1020` list fall past them. Bipolar-only files therefore work with `heuristic` but not `labram` (422).

## Fine-tune LaBraM

1. **Labels.** Clinicians review records in the app and press **Экспорт JSON** (one file per record).
   Write `manifest.csv`:
   ```
   edf,labels,patient
   data/p01_a.edf,data/labels-p01_a.json,P01
   ```
2. **Windows** (split **by patient**, 70/15/15):
   ```bash
   python -m finetune.make_windows manifest.csv data/windows
   ```
   Each window gets the class of a non-rejected label overlapping it by ≥ 2 s, else `background`.
   Rejected model suggestions become `background` — useful hard negatives.
3. **LaBraM repo** (GPU ≥ 16 GB):
   ```bash
   git clone https://github.com/935963004/LaBraM ../LaBraM
   pip install -r requirements-labram.txt   # after installing torch for your CUDA
   cp finetune/dataset.py ../LaBraM/eeg_windows.py
   ```
   In `../LaBraM/run_class_finetuning.py`, add to `get_dataset()`:
   ```python
   elif args.dataset == 'EEGW':
       import eeg_windows
       train_dataset, test_dataset, val_dataset = eeg_windows.prepare("/abs/path/server/data/windows")
       ch_names = eeg_windows.CH_NAMES
       args.nb_classes = 3          # len(CLASSES); use 1 for a binary seizure/background task
       metrics = ["accuracy", "balanced_accuracy", "cohen_kappa", "f1_weighted"]
   ```
4. **Train** from the pre-trained weights (`checkpoints/labram-base.pth` in the LaBraM repo):
   ```bash
   cd ../LaBraM
   OMP_NUM_THREADS=1 torchrun --nnodes=1 --nproc_per_node=1 run_class_finetuning.py \
     --output_dir ./checkpoints/ft_eeg --log_dir ./log/ft_eeg \
     --model labram_base_patch200_200 --finetune ./checkpoints/labram-base.pth \
     --weight_decay 0.05 --batch_size 64 --lr 5e-4 --warmup_epochs 5 --epochs 50 \
     --layer_decay 0.65 --drop_path 0.1 --disable_rel_pos_bias --abs_pos_emb \
     --disable_qkv_bias --dataset EEGW --seed 0
   ```
   Seizures are rare: check per-class recall, not accuracy; add class weights or oversampling if needed.
5. **Serve:**
   ```bash
   MODEL_BACKEND=labram LABRAM_REPO=../LaBraM LABRAM_CKPT=../LaBraM/checkpoints/ft_eeg/checkpoint-best.pth \
     uvicorn eegserver.app:app --port 8000
   ```
   The backend builds the model with the same flags as step 4, scales input by 1/100 and passes
   `input_chans` exactly as LaBraM's `engine_for_finetuning.py` does.

**Checked here (CPU, torch 2.2.2, Python 3.11):** `labram-base.pth` loads into the model (only the new
classifier head is missing, as expected); `/analyze` with the LaBraM backend runs 5 min of EEG (59 windows)
in ~2 s; windows from `make_windows` train with decreasing loss. Not checked: the authors' full
`run_class_finetuning.py` (needs deepspeed, GPU) and accuracy on real data.

## Before real patients

- HTTPS only, authentication, audit log; host in the jurisdiction your data law requires.
- Strip patient identifiers from EDF headers before files leave the clinic (the server never returns them).
- Report metrics on patients the model never saw; keep a held-out set that is never used for tuning.
- LaBraM code is MIT; check the terms of the datasets behind the pre-trained weights before commercial use.
