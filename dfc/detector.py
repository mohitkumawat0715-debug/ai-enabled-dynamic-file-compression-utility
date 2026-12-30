"""Content detection, sampling, and codec heuristic selection."""

from __future__ import annotations

import math
import mimetypes
import pathlib
from collections import Counter
from typing import Any

MAGIC: dict[bytes, str] = {
    b"\x1F\x8B": "gzip",
    b"\x42\x5A\x68": "bz2",
    b"\xFD\x37\x7A\x58\x5A\x00": "xz",
    b"\x28\xB5\x2F\xFD": "zstd",
    b"\xFF\xD8\xFF": "jpeg",
    b"\x89PNG\r\n\x1a\n": "png",
    b"PK\x03\x04": "zip",
    b"PAR1": "parquet",
    b"GIF87a": "gif",
    b"GIF89a": "gif",
    b"%PDF-": "pdf",
}

ALREADY_COMPRESSED_TYPES: frozenset[str] = frozenset(
    {"gzip", "bz2", "xz", "zstd", "jpeg", "png", "zip", "parquet", "gif", "mp4", "webp"}
)

EXTENSION_MIME_FALLBACKS: dict[str, str] = {
    ".ndjson": "application/x-ndjson",
    ".jsonl": "application/x-ndjson",
    ".log": "text/plain",
    ".parquet": "application/vnd.apache.parquet",
    ".zst": "application/zstd",
    ".br": "application/x-brotli",
    ".xz": "application/x-xz",
    ".bz2": "application/x-bzip2",
    ".gz": "application/gzip",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".md": "text/markdown",
}

# Heuristics table: category -> (codec, level, reason)
HEURISTICS: dict[str, tuple[str, int, str]] = {
    "empty": ("store", 0, "Empty file; no compression needed"),
    "already_compressed": ("store", 0, "Already compressed format; store as-is"),
    "high_entropy": ("store", 0, "High entropy (>= 7.8); likely incompressible"),
    "web_text": ("brotli", 5, "Web/markup/JSON text favors brotli ratio"),
    "structured_text": ("zstd", 6, "Delimited/log/NDJSON text favors zstd speed & ratio"),
    "plain_text": ("zstd", 5, "General plain text favors zstd balanced compression"),
    "low_entropy_binary": ("zstd", 6, "Low-entropy binary data compresses well with zstd"),
    "medium_entropy_binary": ("zstd", 3, "Medium-entropy binary data favors fast zstd"),
}

_CANDIDATE_SEPARATORS: tuple[bytes, ...] = (b",", b"\t", b";", b"|")


def magic_type(path: str | pathlib.Path) -> str | None:
    """Detect file type from leading magic bytes."""
    with open(path, "rb") as f:
        head = f.read(16)

    for signature, kind in MAGIC.items():
        if head.startswith(signature):
            return kind

    # Container formats with offset magic signatures
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mp4"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"

    return None


def _detect_line_endings(buf: bytes) -> str:
    """Classify dominant line ending style in a byte sample."""
    crlf = buf.count(b"\r\n")
    lf = buf.count(b"\n") - crlf
    cr = buf.count(b"\r") - crlf

    present = [name for name, count in (("crlf", crlf), ("lf", lf), ("cr", cr)) if count > 0]
    if not present:
        return "none"
    if len(present) > 1:
        return "mixed"
    return present[0]


def _detect_column_separator(buf: bytes, text_ratio: float, nl: int) -> str | None:
    """Detect consistent column separator across sampled text lines."""
    if text_ratio < 0.85 or nl < 2:
        return None

    lines = [line for line in buf.splitlines()[:50] if line.strip()]
    if len(lines) < 2:
        return None

    best_sep: bytes | None = None
    best_score = 0.0

    for sep in _CANDIDATE_SEPARATORS:
        counts = [line.count(sep) for line in lines]
        non_zero = [c for c in counts if c > 0]
        if len(non_zero) < max(2, int(len(lines) * 0.8)):
            continue

        most_common_count, freq = Counter(non_zero).most_common(1)[0]
        consistency = freq / len(lines)
        if consistency >= 0.8:
            score = consistency * most_common_count
            if score > best_score:
                best_score = score
                best_sep = sep

    return best_sep.decode("ascii") if best_sep is not None else None


def sample_stats(path: str | pathlib.Path, n: int = 256 * 1024) -> dict[str, Any]:
    """Compute Shannon entropy, text ratio, newline count, line endings, and column separator."""
    with open(path, "rb") as f:
        buf = f.read(n)

    if not buf:
        return {
            "sample_bytes": 0,
            "entropy": 0.0,
            "text_ratio": 0.0,
            "nl": 0,
            "line_endings": "none",
            "column_separator": None,
        }

    counts = Counter(buf)
    total = len(buf)
    entropy = -sum((v / total) * math.log2(v / total) for v in counts.values())
    text_ratio = sum(32 <= b <= 126 or b in (9, 10, 13) for b in buf) / total
    nl = buf.count(b"\n")
    line_endings = _detect_line_endings(buf)
    column_separator = _detect_column_separator(buf, text_ratio, nl)

    return {
        "sample_bytes": total,
        "entropy": round(entropy, 4),
        "text_ratio": round(text_ratio, 4),
        "nl": nl,
        "line_endings": line_endings,
        "column_separator": column_separator,
    }


def guess_mime(path: str | pathlib.Path) -> str:
    """Guess MIME type using stdlib mimetypes with extension fallbacks."""
    p = pathlib.Path(path)
    ext = p.suffix.lower()
    if ext in EXTENSION_MIME_FALLBACKS:
        return EXTENSION_MIME_FALLBACKS[ext]
    mt, _ = mimetypes.guess_type(str(p))
    return mt or "application/octet-stream"


def pick_codec(detection: dict[str, Any]) -> dict[str, Any]:
    """Select a recommended codec and level from the HEURISTICS table."""
    size = detection["size"]
    mtype = detection["magic_type"]
    mime = detection["mime"]
    stats = detection["stats"]
    entropy = stats["entropy"]
    text_ratio = stats["text_ratio"]
    col_sep = stats["column_separator"]

    if size == 0:
        category = "empty"
    elif mtype in ALREADY_COMPRESSED_TYPES:
        category = "already_compressed"
    elif entropy >= 7.8 and text_ratio < 0.7:
        category = "high_entropy"
    elif mime in {"text/html", "text/css", "application/javascript", "text/javascript", "application/json", "application/xml", "text/xml"}:
        category = "web_text"
    elif col_sep is not None or mime in {"text/csv", "text/tab-separated-values", "application/x-ndjson"}:
        category = "structured_text"
    elif text_ratio >= 0.85:
        category = "plain_text"
    elif entropy < 5.0:
        category = "low_entropy_binary"
    else:
        category = "medium_entropy_binary"

    codec, level, reason = HEURISTICS[category]
    return {
        "category": category,
        "codec": codec,
        "level": level,
        "reason": reason,
    }


def detect(path: str | pathlib.Path, sample_size: int = 256 * 1024) -> dict[str, Any]:
    """Run full content detection and codec heuristic selection on a file."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")

    mtype = magic_type(p)
    mime = guess_mime(p)
    stats = sample_stats(p, n=sample_size)

    result: dict[str, Any] = {
        "path": str(p),
        "extension": p.suffix.lower(),
        "size": p.stat().st_size,
        "magic_type": mtype,
        "mime": mime,
        "stats": stats,
    }
    result["recommendation"] = pick_codec(result)
    return result
