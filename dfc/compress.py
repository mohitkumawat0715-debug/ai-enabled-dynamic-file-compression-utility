"""Streaming and chunked parallel file compressors with .dfc.json manifest writing."""

from __future__ import annotations

import bz2
import gzip
import hashlib
import json
import lzma
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import brotli
import zstandard as zstd

from .strategy import Plan, choose_strategy

DEFAULT_CHUNK_SIZE = 1 << 20  # 1 MiB


def sha256_file(path: str | pathlib.Path, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk_size), b""):
            h.update(block)
    return h.hexdigest()


def _stream_copy(src: pathlib.Path, dst: pathlib.Path, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Copy a file in chunks while computing its SHA-256 digest."""
    h = hashlib.sha256()
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        for block in iter(lambda: fi.read(chunk_size), b""):
            h.update(block)
            fo.write(block)
    return h.hexdigest()


def _compress_zstd_parallel(
    src: pathlib.Path,
    dst: pathlib.Path,
    level: int,
    chunk_size: int,
    workers: int,
) -> str:
    """Compress a file into concatenated independent zstd frames using bounded worker memory."""
    h = hashlib.sha256()

    def _compress_chunk(data: bytes) -> bytes:
        cctx = zstd.ZstdCompressor(level=level)
        return cctx.compress(data)

    max_in_flight = max(2, workers * 2)
    with open(src, "rb") as fi, open(dst, "wb") as fo, ThreadPoolExecutor(max_workers=workers) as pool:
        pending = []
        while True:
            chunk = fi.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
            pending.append(pool.submit(_compress_chunk, chunk))
            if len(pending) >= max_in_flight:
                fo.write(pending.pop(0).result())
        for fut in pending:
            fo.write(fut.result())

    return h.hexdigest()


def _manifest(
    src: str | pathlib.Path,
    dst: str | pathlib.Path,
    plan: Plan,
    dict_size: int = 0,
    sha256: str | None = None,
) -> dict[str, Any]:
    """Write and return the .dfc.json manifest for a compressed output."""
    src_path = pathlib.Path(src)
    dst_path = pathlib.Path(dst)
    man: dict[str, Any] = {
        "source": str(src_path),
        "output": str(dst_path),
        "codec": plan.codec,
        "level": plan.level,
        "chunk": plan.chunk,
        "dict_id": plan.dict_id,
        "sha256": sha256 if sha256 is not None else sha256_file(src_path),
        "orig_bytes": src_path.stat().st_size,
        "out_bytes": dst_path.stat().st_size,
    }
    manifest_path = pathlib.Path(f"{dst_path}.dfc.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(man, f, indent=2)
    return man


def compress_file(
    src: str | pathlib.Path,
    dst: str | pathlib.Path | None = None,
    mode: str = "auto",
    *,
    parallel: bool = False,
) -> dict[str, Any]:
    """Compress a file using the strategy-selected codec in streaming chunks and write a manifest."""
    p = pathlib.Path(src)
    plan = choose_strategy(p, mode)
    chunk_size = plan.chunk or DEFAULT_CHUNK_SIZE

    if plan.store or plan.codec == "store":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.store")
        if out.exists():
            out.unlink()
        try:
            os.link(p, out)
            digest = sha256_file(p)
        except OSError:
            digest = _stream_copy(p, out, DEFAULT_CHUNK_SIZE)
        return _manifest(p, out, plan, 0, sha256=digest)

    if plan.codec == "zstd":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.zst")
        level = max(1, min(22, plan.level))
        if parallel:
            workers = plan.threads if plan.threads > 0 else (os.cpu_count() or 2)
            digest = _compress_zstd_parallel(p, out, level, chunk_size, workers)
        else:
            cctx = zstd.ZstdCompressor(level=level, threads=plan.threads or 0)
            h = hashlib.sha256()
            with open(p, "rb") as fi, open(out, "wb") as fo:
                with cctx.stream_writer(fo, closefd=False) as zw:
                    for chunk in iter(lambda: fi.read(chunk_size), b""):
                        h.update(chunk)
                        zw.write(chunk)
            digest = h.hexdigest()
        return _manifest(p, out, plan, 0, sha256=digest)

    if plan.codec == "brotli":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.br")
        quality = max(0, min(11, plan.level))
        enc = brotli.Compressor(quality=quality)
        h = hashlib.sha256()
        with open(p, "rb") as fi, open(out, "wb") as fo:
            for chunk in iter(lambda: fi.read(chunk_size), b""):
                h.update(chunk)
                data = enc.process(chunk)
                if data:
                    fo.write(data)
            tail = enc.finish()
            if tail:
                fo.write(tail)
        return _manifest(p, out, plan, 0, sha256=h.hexdigest())

    if plan.codec == "gzip":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.gz")
        level = max(0, min(9, plan.level))
        h = hashlib.sha256()
        with open(p, "rb") as fi, gzip.open(out, "wb", compresslevel=level) as fo:
            for chunk in iter(lambda: fi.read(chunk_size), b""):
                h.update(chunk)
                fo.write(chunk)
        return _manifest(p, out, plan, 0, sha256=h.hexdigest())

    if plan.codec == "bz2":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.bz2")
        level = max(1, min(9, plan.level))
        h = hashlib.sha256()
        with open(p, "rb") as fi, bz2.open(out, "wb", compresslevel=level) as fo:
            for chunk in iter(lambda: fi.read(chunk_size), b""):
                h.update(chunk)
                fo.write(chunk)
        return _manifest(p, out, plan, 0, sha256=h.hexdigest())

    if plan.codec == "lzma":
        out = pathlib.Path(dst) if dst else pathlib.Path(f"{p}.xz")
        preset = max(0, min(9, plan.level))
        h = hashlib.sha256()
        with open(p, "rb") as fi, lzma.open(out, "wb", preset=preset) as fo:
            for chunk in iter(lambda: fi.read(chunk_size), b""):
                h.update(chunk)
                fo.write(chunk)
        return _manifest(p, out, plan, 0, sha256=h.hexdigest())

    raise ValueError(f"Unsupported codec: {plan.codec!r}")
