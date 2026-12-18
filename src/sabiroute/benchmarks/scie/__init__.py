"""SCIE baseline benchmark harness (SCIE-02): dataset format and replay."""

from .dataset import DATASET_SCHEMA_VERSION, DatasetEntry, load_dataset, scrub_entry
from .replay import ReplayReport, replay_dataset

__all__ = [
    "DATASET_SCHEMA_VERSION",
    "DatasetEntry",
    "ReplayReport",
    "load_dataset",
    "replay_dataset",
    "scrub_entry",
]
