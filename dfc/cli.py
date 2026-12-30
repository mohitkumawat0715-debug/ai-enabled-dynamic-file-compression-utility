"""Command-line interface for the Dynamic File Compression Utility (dfc)."""

from __future__ import annotations

import argparse
import pathlib
import sys
import time

from .archive import compress_folder, decompress_folder
from .compress import compress_file
from .dict_train import train_dict
from .verify import decompress, verify


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="dfc",
        description="Dynamic File Compression Utility (content-aware lossless compression).",
    )
    sub = ap.add_subparsers(dest="cmd")

    c = sub.add_parser("compress", help="Compress a file or folder")
    c.add_argument("path", help="Input file or folder path")
    c.add_argument("-o", "--output", default=None, help="Optional output file path (single file)")
    c.add_argument(
        "--mode",
        choices=["auto", "fast", "balanced", "max", "archive", "ndjson"],
        default="auto",
        help="Compression mode (default: auto)",
    )
    c.add_argument(
        "--parallel",
        action="store_true",
        help="Enable chunked parallel compression where supported",
    )

    d = sub.add_parser("decompress", help="Decompress a compressed file or .tar.zst archive")
    d.add_argument("path", help="Compressed file path (.tar.zst, .zst, .br, .gz, .bz2, .xz, .store)")
    d.add_argument("-o", "--output", default=None, help="Optional destination path or directory")
    d.add_argument("--dict", dest="dict_path", default=None, help="Optional zstd .dict file")

    v = sub.add_parser("verify", help="Verify a compressed file against its .dfc.json manifest")
    v.add_argument("manifest", help="Path to .dfc.json manifest")
    v.add_argument("--dict", dest="dict_path", default=None, help="Optional zstd .dict file")

    t = sub.add_parser("train-dict", help="Train a zstd dictionary from sample files")
    t.add_argument("--glob", default="samples/*.log", help="Glob pattern for sample files")
    t.add_argument("--size", type=int, default=112 * 1024, help="Target dictionary size in bytes")
    t.add_argument("--out-dir", default=".", help="Directory to save the trained .dict file")

    return ap


def _print_compress_result(man: dict, elapsed: float) -> None:
    orig = man["orig_bytes"]
    ratio = (man["out_bytes"] / orig) if orig else 1.0
    print(
        f"OK {man['output']}  ratio={ratio:.3f}  "
        f"codec={man['codec']} level={man['level']}  {elapsed:.2f}s"
    )


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    try:
        if args.cmd == "compress":
            target = pathlib.Path(args.path)
            if args.mode == "archive":
                t0 = time.time()
                orig_bytes = sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) if target.is_dir() else 0
                out = compress_folder(target, dst=args.output)
                out_bytes = pathlib.Path(out).stat().st_size
                ratio = (out_bytes / orig_bytes) if orig_bytes else 1.0
                print(f"OK {out}  ratio={ratio:.3f}  codec=zstd(tar) level=8  {time.time() - t0:.2f}s")
            elif target.is_dir():
                files = sorted(p for p in target.rglob("*") if p.is_file())
                if not files:
                    print(f"No files found in directory: {target}", file=sys.stderr)
                    return 1
                for f in files:
                    t0 = time.time()
                    man = compress_file(f, mode=args.mode, parallel=args.parallel)
                    _print_compress_result(man, time.time() - t0)
            else:
                t0 = time.time()
                man = compress_file(
                    args.path,
                    dst=args.output,
                    mode=args.mode,
                    parallel=args.parallel,
                )
                _print_compress_result(man, time.time() - t0)
            return 0

        if args.cmd == "decompress":
            if str(args.path).endswith(".tar.zst"):
                out_dir = decompress_folder(args.path, dst_dir=args.output)
                print(f"OK extracted -> {out_dir}")
            else:
                out = decompress(args.path, dst=args.output, dict_path=args.dict_path)
                print(f"OK decompressed -> {out}")
            return 0

        if args.cmd == "verify":
            ok = verify(args.manifest, dict_path=args.dict_path)
            print("OK" if ok else "FAIL")
            return 0 if ok else 1

        if args.cmd == "train-dict":
            did = train_dict(args.glob, args.size, output_dir=args.out_dir)
            out_file = pathlib.Path(args.out_dir) / f"{did}.dict"
            print(f"dict saved: {out_file}")
            return 0

        ap.print_help()
        return 0
    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
