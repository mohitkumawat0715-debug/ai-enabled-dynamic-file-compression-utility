"""Uniform streaming decompressor and .dfc.json manifest integrity verifier."""

from __future__ import annotations

import bz2
import gzip
import hashlib
import json
import lzma
from pathlib import Path
from typing import BinaryIO

import brotli
import zstandard as zstd

from .dict_train import load_dict

CHUNK_SIZE = 1 << 20  # 1 MiB


def sha256_stream(fp: BinaryIO, chunk_size: int = CHUNK_SIZE) -> str:
    """Compute SHA-256 hex digest from a binary stream in chunks."""
    h = hashlib.sha256()
    for block in iter(lambda: fp.read(chunk_size), b""):
        h.update(block)
    return h.hexdigest()


def _copy_stream(fi: BinaryIO, fo: BinaryIO, chunk_size: int = CHUNK_SIZE) -> None:
    """Copy a binary stream to another in fixed-size chunks."""
    for block in iter(lambda: fi.read(chunk_size), b""):
        fo.write(block)


def decompress(
    src: str | Path,
    dst: str | Path | None = None,
    *,
    dict_path: str | Path | None = None,
) -> Path:
    """Stream-decompress .zst, .br, .gz, .bz2, .xz, or .store files without loading full files."""
    src_str = str(src)
    src_path = Path(src_str)
    if not src_path.is_file():
        raise FileNotFoundError(f"Compressed file not found: {src_path}")

    if src_str.endswith(".zst"):
        out_path = Path(dst) if dst else Path(src_str[:-4])
        dict_data = load_dict(dict_path) if dict_path else None
        dctx = zstd.ZstdDecompressor(dict_data=dict_data)
        with open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            with dctx.stream_reader(fi, closefd=False, read_across_frames=True) as dr:
                _copy_stream(dr, fo)
        return out_path

    if src_str.endswith(".br"):
        out_path = Path(dst) if dst else Path(src_str[:-3])
        dec = brotli.Decompressor()
        with open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            for chunk in iter(lambda: fi.read(CHUNK_SIZE), b""):
                data = dec.process(chunk)
                if data:
                    fo.write(data)
        return out_path

    if src_str.endswith(".gz"):
        out_path = Path(dst) if dst else Path(src_str[:-3])
        with gzip.open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            _copy_stream(fi, fo)
        return out_path

    if src_str.endswith(".bz2"):
        out_path = Path(dst) if dst else Path(src_str[:-4])
        with bz2.open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            _copy_stream(fi, fo)
        return out_path

    if src_str.endswith(".xz"):
        out_path = Path(dst) if dst else Path(src_str[:-3])
        with lzma.open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            _copy_stream(fi, fo)
        return out_path

    if src_str.endswith(".store"):
        out_path = Path(dst) if dst else Path(src_str[:-6])
        with open(src_path, "rb") as fi, open(out_path, "wb") as fo:
            _copy_stream(fi, fo)
        return out_path

    raise ValueError(f"Unknown compressed extension: {src_path.name!r}")


def verify(manifest_path: str | Path, *, dict_path: str | Path | None = None) -> bool:
    """Round-trip decompress the artifact referenced by a .dfc.json manifest and verify SHA-256."""
    mf_path = Path(manifest_path)
    man = json.loads(mf_path.read_text(encoding="utf-8"))
    out = man["output"]
    tmp = Path(f"{out}.verify.tmp")

    try:
        decompress(out, tmp, dict_path=dict_path)
        with open(tmp, "rb") as fp:
            digest = sha256_stream(fp)
        return digest == man["sha256"]
    finally:
        tmp.unlink(missing_ok=True)
