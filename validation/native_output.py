"""Read full-precision measurements emitted by the companion Rust binary."""

import os
from pathlib import Path


def read_values(path):
    observations = {}
    for line in path.read_text().splitlines():
        key, value = line.split("\t")
        if key in observations:
            raise ValueError(f"Duplicate measurement {key}")
        observations[key] = float(value)
    return observations


values = read_values(
    Path(os.getenv("MDD_NATIVE", Path(__file__).resolve().parents[1] / "evidence" / "native.tsv"))
)
