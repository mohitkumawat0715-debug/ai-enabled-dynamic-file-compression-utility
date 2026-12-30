"""Optional zstd dictionary training and loading for repetitive text/log corpora."""

from __future__ import annotations

import glob
import pathlib
import random

import zstandard as zstd

DEFAULT_DICT_SIZE = 112 * 1024  # 112 KiB
SAMPLE_CHUNK_SIZE = 4096        # 4 KiB
MAX_SAMPLES_PER_FILE = 50


def train_dict(
    glob_pattern: str = "samples/*.log",
    dict_size: int = DEFAULT_DICT_SIZE,
    *,
    output_dir: str | pathlib.Path = ".",
    sample_chunk: int = SAMPLE_CHUNK_SIZE,
    max_samples_per_file: int = MAX_SAMPLES_PER_FILE,
    seed: int | None = None,
) -> str:
    """Train a zstd dictionary from 4 KB random chunks of matched files and write <dict_id>.dict."""
    if dict_size < 256:
        raise ValueError(f"dict_size must be at least 256 bytes, got {dict_size}")

    paths = sorted(
        p for p in (pathlib.Path(m) for m in glob.glob(glob_pattern, recursive=True))
        if p.is_file()
    )
    if not paths:
        raise FileNotFoundError(f"No sample files matched pattern: {glob_pattern!r}")

    rng = random.Random(seed)
    samples: list[bytes] = []

    for p in paths:
        size = p.stat().st_size
        if size == 0:
            continue
        with open(p, "rb") as f:
            if size <= sample_chunk:
                data = f.read(size)
                if data:
                    samples.append(data)
            else:
                num_samples = min(max_samples_per_file, max(1, size // sample_chunk))
                max_offset = size - sample_chunk
                for _ in range(num_samples):
                    offset = rng.randrange(0, max_offset + 1)
                    f.seek(offset)
                    chunk = f.read(sample_chunk)
                    if chunk:
                        samples.append(chunk)

    total_bytes = sum(len(s) for s in samples)
    if len(samples) < 5 or total_bytes < dict_size:
        raise ValueError(
            f"Insufficient sample data to train a {dict_size}-byte dictionary: "
            f"collected {len(samples)} samples ({total_bytes} bytes) from {len(paths)} file(s). "
            f"Provide more sample data or a smaller dict_size."
        )

    try:
        trained = zstd.train_dictionary(dict_size, samples)
    except zstd.ZstdError as exc:
        raise ValueError(
            f"zstd dictionary training failed ({len(samples)} samples, {total_bytes} bytes, "
            f"dict_size={dict_size}): {exc}"
        ) from exc

    did = f"zstd_{dict_size}_{len(paths)}"
    out_dir = pathlib.Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dict_path = out_dir / f"{did}.dict"
    dict_path.write_bytes(trained.as_bytes())
    return did


def load_dict(dict_path: str | pathlib.Path) -> zstd.ZstdCompressionDict:
    """Load a previously trained zstd dictionary from a .dict file."""
    p = pathlib.Path(dict_path)
    if not p.is_file():
        raise FileNotFoundError(f"Dictionary file not found: {p}")
    return zstd.ZstdCompressionDict(p.read_bytes())
