"""Streaming tar-to-zstd folder archiver and safe extractor."""

from __future__ import annotations

import pathlib
import tarfile

import zstandard as zstd


def _is_within_directory(base_dir: pathlib.Path, target: pathlib.Path) -> bool:
    """Return True if target resolves inside base_dir (or equals base_dir)."""
    try:
        target.resolve().relative_to(base_dir.resolve())
        return True
    except ValueError:
        return False


def _validate_member(member: tarfile.TarInfo, dest_dir: pathlib.Path) -> None:
    """Reject tar members attempting path traversal or unsafe links outside dest_dir."""
    member_path = pathlib.PurePosixPath(member.name)
    if member_path.is_absolute() or ".." in member_path.parts:
        raise ValueError(f"Unsafe path in archive: {member.name!r}")

    target_path = (dest_dir / member.name).resolve()
    if not _is_within_directory(dest_dir, target_path):
        raise ValueError(f"Archive member escapes destination directory: {member.name!r}")

    if member.issym() or member.islnk():
        link_base = target_path.parent if member.issym() else dest_dir
        link_target = (link_base / member.linkname).resolve()
        if not _is_within_directory(dest_dir, link_target):
            raise ValueError(
                f"Archive link escapes destination directory: {member.name!r} -> {member.linkname!r}"
            )


def compress_folder(
    folder: str | pathlib.Path,
    dst: str | pathlib.Path | None = None,
    level: int = 8,
) -> str:
    """Stream a folder into a tar archive compressed with zstd (.tar.zst)."""
    src_dir = pathlib.Path(folder)
    if not src_dir.exists():
        raise FileNotFoundError(f"Folder not found: {src_dir}")
    if not src_dir.is_dir():
        raise NotADirectoryError(f"Expected a directory for archive mode: {src_dir}")

    out_path = str(dst) if dst else f"{src_dir.name}.tar.zst"
    clamped_level = max(1, min(22, level))
    cctx = zstd.ZstdCompressor(level=clamped_level)

    with open(out_path, "wb") as fo:
        with cctx.stream_writer(fo, closefd=False) as zw:
            with tarfile.open(mode="w|", fileobj=zw) as tar:
                tar.add(src_dir, arcname=src_dir.name)

    return out_path


def decompress_folder(
    src: str | pathlib.Path,
    dst_dir: str | pathlib.Path | None = None,
) -> pathlib.Path:
    """Safely stream-extract a .tar.zst archive into dst_dir, preventing path traversal."""
    src_path = pathlib.Path(src)
    if not src_path.is_file():
        raise FileNotFoundError(f"Archive not found: {src_path}")

    dest = pathlib.Path(dst_dir) if dst_dir else pathlib.Path(".")
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()

    dctx = zstd.ZstdDecompressor()
    with open(src_path, "rb") as fi:
        with dctx.stream_reader(fi, closefd=False, read_across_frames=True) as dr:
            with tarfile.open(mode="r|", fileobj=dr) as tar:
                for member in tar:
                    _validate_member(member, dest_resolved)
                    tar.extract(member, path=dest_resolved, set_attrs=True)

    return dest
