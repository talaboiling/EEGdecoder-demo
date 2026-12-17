"""Dataset for LaBraM's run_class_finetuning.py. Copy this file into the LaBraM repo and
add a branch to get_dataset() there (see server/README.md)."""
import os
import pickle

import torch

# Same 19 referential leads, in the same order, as eegserver.montage.MODEL_NAMES
CH_NAMES = ["FP1", "FP2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2", "F7", "F8",
            "T3", "T4", "T5", "T6", "FZ", "CZ", "PZ"]


class EEGWindows(torch.utils.data.Dataset):
    def __init__(self, root):
        self.root = root
        self.files = sorted(f for f in os.listdir(root) if f.endswith(".pkl"))

    def __len__(self):
        return len(self.files)

    def __getitem__(self, i):
        s = pickle.load(open(os.path.join(self.root, self.files[i]), "rb"))
        return torch.from_numpy(s["signal"]).float(), int(s["label"])


def prepare(root):
    return tuple(EEGWindows(os.path.join(root, k)) for k in ("train", "test", "val"))
