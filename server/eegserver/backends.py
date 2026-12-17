"""Model backends. Each returns class probabilities per window: [n_win, n_classes]."""
import os
import sys

import numpy as np

from .config import settings
from .montage import MODEL_NAMES


class Backend:
    name = "base"
    version = "0"
    classes: list[str] = []

    def predict(self, bip: np.ndarray, mono: np.ndarray | None) -> np.ndarray:
        """bip: [n, 16, win], mono: [n, 19, win] or None; µV at 200 Hz."""
        raise NotImplementedError


def _sig(z):
    return 1 / (1 + np.exp(-z))


class HeuristicBackend(Backend):
    """Placeholder without ML so the API works end to end before a model is trained.
    Seizure ~ line length far above the record's own baseline; artifact ~ high-frequency (EMG) share, both relative to the same record."""
    name = "heuristic"
    version = "rules-0.1"
    classes = ["background", "seizure", "artifact"]

    def predict(self, bip, mono=None):
        w = bip
        ll = np.abs(np.diff(w, axis=-1)).mean(-1)  # [n, 16]
        med = np.median(ll, 0)
        mad = np.median(np.abs(ll - med), 0) + 1e-6
        z = np.sort((ll - med) / (1.4826 * mad), axis=1)[:, -4:].mean(1)  # top-4 leads
        spec = np.abs(np.fft.rfft(w, axis=-1)) ** 2
        f = np.fft.rfftfreq(w.shape[-1], 1 / settings.fs)
        hf = spec[..., f > 30].sum(-1) / (spec[..., (f > 1) & (f < 30)].sum(-1) + 1e-9)
        hz = np.median(hf, 1)
        hz = (hz - np.median(hz)) / (1.4826 * np.median(np.abs(hz - np.median(hz))) + 1e-6)
        p_art = _sig(hz - 4)  # EMG share far above this record's own baseline
        p_sz = _sig(z - 4) * (1 - p_art)
        p_bg = np.clip(1 - p_sz - p_art, 0, 1)
        p = np.stack([p_bg, p_sz, p_art], 1)
        return p / p.sum(1, keepdims=True)


def labram_input_chans(repo: str, names: list[str]) -> list[int]:
    """Same as LaBraM's utils.get_input_chans, read without importing utils.py (it pulls h5py, pyhealth…)."""
    import ast
    tree = ast.parse(open(os.path.join(repo, "utils.py"), encoding="utf-8").read())
    std = next(ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "standard_1020" for t in n.targets))
    return [0] + [std.index(n) + 1 for n in names]  # 0 = CLS token


class LabramBackend(Backend):
    """LaBraM fine-tuned with run_class_finetuning.py (flags: --model labram_base_patch200_200
    --disable_rel_pos_bias --abs_pos_emb --disable_qkv_bias), 19 referential leads, 200 Hz."""
    name = "labram"

    def __init__(self):
        import torch
        sys.path.insert(0, os.path.abspath(settings.labram_repo))
        import modeling_finetune  # noqa: F401  registers labram_* models in timm
        from timm.models import create_model

        if not settings.labram_ckpt or not os.path.exists(settings.labram_ckpt):
            raise FileNotFoundError("Set LABRAM_CKPT to a fine-tuned checkpoint")
        self.classes = settings.classes
        k = len(self.classes)
        self.binary = k == 2
        self.torch = torch
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        m = create_model(
            "labram_base_patch200_200", pretrained=False, num_classes=1 if self.binary else k,
            drop_rate=0.0, drop_path_rate=0.0, attn_drop_rate=0.0, drop_block_rate=None,
            use_mean_pooling=True, init_scale=0.001, use_rel_pos_bias=False,
            use_abs_pos_emb=True, init_values=0.1, qkv_bias=False,
        )
        ck = torch.load(settings.labram_ckpt, map_location="cpu")
        sd = ck.get("model", ck.get("module", ck))
        miss = m.load_state_dict(sd, strict=False).missing_keys
        if any(x.startswith("head.") for x in miss):
            raise ValueError("Checkpoint has no classifier head: use a fine-tuned checkpoint, not labram-base.pth")
        self.model = m.eval().to(self.dev)
        self.input_chans = labram_input_chans(settings.labram_repo, MODEL_NAMES)
        self.version = os.path.basename(settings.labram_ckpt)

    def predict(self, bip, mono, batch=32):
        if mono is None:
            raise ValueError("LaBraM needs referential leads: " + ", ".join(MODEL_NAMES))
        w = mono
        t = self.torch
        out = []
        with t.no_grad():
            for i in range(0, len(w), batch):
                x = t.from_numpy(w[i:i + batch]).float().to(self.dev) / 100  # as engine_for_finetuning.py
                x = x.reshape(x.shape[0], x.shape[1], -1, 200)  # B N (A T) -> B N A T
                y = self.model(x, input_chans=self.input_chans)
                if self.binary:
                    p = t.sigmoid(y).squeeze(-1)
                    y = t.stack([1 - p, p], -1)
                else:
                    y = y.softmax(-1)
                out.append(y.cpu().numpy())
        return np.concatenate(out)


def load_backend() -> Backend:
    return LabramBackend() if settings.backend == "labram" else HeuristicBackend()
