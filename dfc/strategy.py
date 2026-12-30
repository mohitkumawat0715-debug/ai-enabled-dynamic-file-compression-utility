"""Strategy selection mapping content detection signals and mode to a compression plan."""

from __future__ import annotations

import pathlib
from dataclasses import dataclass

from .detector import ALREADY_COMPRESSED_TYPES, guess_mime, magic_type, sample_stats

VALID_MODES: frozenset[str] = frozenset(
    {"auto", "fast", "balanced", "max", "archive", "ndjson"}
)

STRUCTURED_TEXT_MIMES: frozenset[str] = frozenset(
    {
        "application/json",
        "application/x-ndjson",
        "text/csv",
        "text/tab-separated-values",
    }
)

WEB_TEXT_MIMES: frozenset[str] = frozenset(
    {
        "text/html",
        "text/css",
        "application/javascript",
        "text/javascript",
        "application/xml",
        "text/xml",
    }
)

MB = 1024 * 1024


@dataclass
class Plan:
    codec: str
    level: int
    chunk: int
    threads: int
    store: bool = False
    dict_id: str | None = None


def choose_strategy(
    path: str | pathlib.Path,
    mode: str = "auto",
    *,
    dict_id: str | None = None,
    threads: int = 0,
) -> Plan:
    """Return a compression Plan given file signals (magic, MIME, entropy) and mode."""
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode {mode!r}. Expected one of: {sorted(VALID_MODES)}")

    p = pathlib.Path(path)

    # Archive mode (directories or tar+compress bundles) favors fast, low-level zstd
    if mode == "archive" or p.is_dir():
        return Plan(codec="zstd", level=3, chunk=2 * MB, threads=threads, dict_id=dict_id)

    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")

    # Frame-aware NDJSON mode favors high-ratio zstd with optional dictionary
    if mode == "ndjson":
        return Plan(codec="zstd", level=10, chunk=4 * MB, threads=threads, dict_id=dict_id)

    mt = magic_type(p)
    mime = guess_mime(p)

    # Already-compressed archives/media should be stored as-is
    if mt in ALREADY_COMPRESSED_TYPES or mime.startswith(("image/", "video/")):
        return Plan(codec="store", level=0, chunk=0, threads=0, store=True)

    stats = sample_stats(p)
    entropy = stats["entropy"]
    text_ratio = stats["text_ratio"]
    col_sep = stats["column_separator"]

    # Empty or high-entropy incompressible binary data
    if stats["sample_bytes"] == 0 or (entropy >= 7.8 and text_ratio < 0.7):
        return Plan(codec="store", level=0, chunk=0, threads=0, store=True)

    # Explicit speed/ratio trade-off modes
    if mode == "fast":
        return Plan(codec="zstd", level=3, chunk=1 * MB, threads=threads, dict_id=dict_id)

    if mode == "balanced":
        return Plan(codec="zstd", level=6, chunk=2 * MB, threads=threads, dict_id=dict_id)

    if mode == "max":
        if dict_id is not None:
            return Plan(codec="zstd", level=19, chunk=1 * MB, threads=threads, dict_id=dict_id)
        return Plan(codec="lzma", level=7, chunk=1 * MB, threads=threads)

    # Auto mode: content-aware selection
    # 1. Structured text (CSV, TSV, JSON, NDJSON)
    if mime in STRUCTURED_TEXT_MIMES or col_sep is not None:
        return Plan(codec="zstd", level=10, chunk=4 * MB, threads=threads, dict_id=dict_id)

    # 2. Web/markup text favors brotli
    if mime in WEB_TEXT_MIMES:
        return Plan(codec="brotli", level=6, chunk=2 * MB, threads=threads)

    # 3. General text / logs (high text_ratio, moderate entropy)
    texty = text_ratio > 0.7 and entropy < 7.7
    if "text" in mime or texty:
        return Plan(codec="zstd", level=8, chunk=4 * MB, threads=threads, dict_id=dict_id)

    # 4. Low-entropy binary favors lzma for high ratio
    if entropy < 5.0:
        return Plan(codec="lzma", level=6, chunk=1 * MB, threads=threads)

    # 5. Default balanced fallback
    return Plan(codec="zstd", level=6, chunk=2 * MB, threads=threads, dict_id=dict_id)
