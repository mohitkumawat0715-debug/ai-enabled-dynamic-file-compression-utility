"""Benchmark ratio vs throughput across fast, balanced, and max modes on synthetic text."""

from __future__ import annotations

import pathlib
import shutil
import tempfile
import time

from dfc.compress import compress_file
from dfc.verify import decompress, verify


def _generate_synthetic_text(path: pathlib.Path, lines: int = 30_000) -> int:
    services = ("auth-api", "billing-svc", "ingest-worker", "search-node")
    regions = ("us-east-1", "us-west-2", "eu-west-1")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("id,timestamp,service,region,status,latency_ms,message\n")
        for i in range(1, lines + 1):
            svc = services[i % len(services)]
            reg = regions[i % len(regions)]
            status = 200 if i % 17 else 503
            latency = 8 + (i * 7) % 120
            f.write(
                f"{i},2026-12-30T07:{(i // 60) % 60:02d}:{i % 60:02d}Z,"
                f"{svc},{reg},{status},{latency},request processed cleanly\n"
            )
    return path.stat().st_size


def run_benchmark() -> None:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="dfc_bench_"))
    try:
        src = tmp / "synthetic_logs.csv"
        orig_bytes = _generate_synthetic_text(src)
        orig_mb = orig_bytes / (1024 * 1024)

        print(f"Benchmark input: {src.name} ({orig_bytes:,} bytes / {orig_mb:.2f} MiB)\n")
        header = (
            f"{'Mode':<10} {'Codec':<8} {'Level':>5} {'Out Bytes':>12} "
            f"{'Ratio':>8} {'Comp (MB/s)':>12} {'Decomp (MB/s)':>14} {'Verified':>9}"
        )
        print(header)
        print("-" * len(header))

        for mode in ("fast", "balanced", "max"):
            t0 = time.perf_counter()
            man = compress_file(src, mode=mode)
            comp_sec = max(time.perf_counter() - t0, 1e-9)

            out_path = pathlib.Path(man["output"])
            restored = tmp / f"restored_{mode}.csv"

            t1 = time.perf_counter()
            decompress(out_path, restored)
            decomp_sec = max(time.perf_counter() - t1, 1e-9)

            ok = verify(f"{out_path}.dfc.json")
            ratio = man["out_bytes"] / orig_bytes
            comp_mb_s = orig_mb / comp_sec
            decomp_mb_s = orig_mb / decomp_sec

            print(
                f"{mode:<10} {man['codec']:<8} {man['level']:>5} {man['out_bytes']:>12,} "
                f"{ratio:>8.4f} {comp_mb_s:>12.2f} {decomp_mb_s:>14.2f} {str(ok):>9}"
            )

            restored.unlink(missing_ok=True)
            out_path.unlink(missing_ok=True)
            pathlib.Path(f"{out_path}.dfc.json").unlink(missing_ok=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    run_benchmark()
