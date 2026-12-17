"""Dataset for LaBraM's run_class_finetuning.py. Copy this file into the LaBraM repo and
add a branch to get_dataset() there (see server/README.md)."""
import os
import pickle

import torch

# Same 16 bipolar leads, in the same order, as eegserver.montage.MODEL_NAMES
CH_NAMES = ["FP1-F7", "F7-T7", "T7-P7", "P7-O1", "FP2-F8", "F8-T8", "T8-P8", "P8-O2",
            "FP1-F3", "F3-C3", "C3-P3", "P3-O1", "FP2-F4", "F4-C4", "C4-P4", "P4-O2"]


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
