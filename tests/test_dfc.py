"""Unit tests for dfc round-trip compression, verification, decompression, and archiving."""

from __future__ import annotations

import os
import pathlib

from dfc.archive import compress_folder, decompress_folder
from dfc.compress import compress_file
from dfc.verify import decompress, verify


def _make_file(directory: pathlib.Path, name: str, data: bytes) -> pathlib.Path:
    p = directory / name
    p.write_bytes(data)
    return p


def test_roundtrip_text(tmp_path: pathlib.Path) -> None:
    original = (b"2026-12-30T07:00:00Z INFO service=auth status=ok latency_ms=14\n") * 500
    src = _make_file(tmp_path, "sample.log", original)

    man = compress_file(src, mode="auto")
    assert man["codec"] == "zstd"
    assert man["out_bytes"] < man["orig_bytes"]
    assert verify(f"{man['output']}.dfc.json") is True

    restored = tmp_path / "restored.log"
    decompress(man["output"], restored)
    assert restored.read_bytes() == original


def test_roundtrip_binary(tmp_path: pathlib.Path) -> None:
    original = os.urandom(20_000)
    src = _make_file(tmp_path, "random.bin", original)

    man = compress_file(src, mode="max")
    assert verify(f"{man['output']}.dfc.json") is True

    restored = tmp_path / "restored.bin"
    decompress(man["output"], restored)
    assert restored.read_bytes() == original


def test_empty_file(tmp_path: pathlib.Path) -> None:
    src = _make_file(tmp_path, "empty.txt", b"")

    man = compress_file(src, mode="auto")
    assert man["orig_bytes"] == 0
    assert man["out_bytes"] == 0
    assert verify(f"{man['output']}.dfc.json") is True

    restored = tmp_path / "restored_empty.txt"
    decompress(man["output"], restored)
    assert restored.read_bytes() == b""


def test_archive_folder(tmp_path: pathlib.Path) -> None:
    folder = tmp_path / "small_files"
    nested = folder / "nested"
    nested.mkdir(parents=True)

    expected: dict[pathlib.Path, bytes] = {}
    for i in range(15):
        rel = pathlib.Path(f"item_{i:02d}.txt")
        data = f"record={i} status=ok payload=alpha_{i}\n".encode("utf-8") * 10
        (folder / rel).write_bytes(data)
        expected[rel] = data

    for i in range(5):
        rel = pathlib.Path("nested") / f"sub_{i:02d}.txt"
        data = f"nested={i} ok\n".encode("utf-8") * 5
        (folder / rel).write_bytes(data)
        expected[rel] = data

    archive_path = tmp_path / "small_files.tar.zst"
    out = compress_folder(folder, dst=archive_path)
    assert pathlib.Path(out).is_file()

    extract_dir = tmp_path / "extracted"
    decompress_folder(out, dst_dir=extract_dir)

    extracted_root = extract_dir / folder.name
    actual_rels = sorted(
        p.relative_to(extracted_root) for p in extracted_root.rglob("*") if p.is_file()
    )
    assert actual_rels == sorted(expected.keys())
    for rel, orig_bytes in expected.items():
        assert (extracted_root / rel).read_bytes() == orig_bytes
