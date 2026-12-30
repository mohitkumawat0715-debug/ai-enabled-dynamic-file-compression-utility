# AI Enabled Dynamic File Compression Utility

Adaptive, rule-based file type detection that auto-selects `zstd` / `brotli` / `gzip` / `bz2` / `lzma`.

---

## Features

- **Content Detection**: Magic bytes, MIME fallback, Shannon entropy, text ratio, line endings, and column separator sampling.
- **Auto Codec Selection**: Adaptive, rule-based strategy choosing codec, level, chunk size, and store bypass for already-compressed files.
- **Streaming & Parallel Compression**: Memory-safe chunked streaming across `zstd`, `brotli`, `gzip`, `bz2`, `lzma`, and `store`.
- **SHA-256 Verification**: `.dfc.json` manifest generation with round-trip decompression and SHA-256 verification.
- **Exact Match Guarantee**: Byte-for-byte lossless restoration verified against the original SHA-256 digest.
- **Folder Archive Mode**: Streaming `tar` → `zstd` (`.tar.zst`) for many small files with zip-slip / path-traversal protection on extract.
- **CLI (`dfc`)**: Ergonomic command-line interface (`compress`, `decompress`, `verify`, `train-dict`) runnable via `python -m dfc`.
- **Streamlit Dashboard**: Interactive web UI for uploading files, running real compression & verification, inspecting manifests, and downloading outputs.

---

## Live Result (`upload_test.csv`)

- **Original Size → Compressed Size**: `99.51 KB` → `12.52 KB`
- **Space Saved**: `87.42%` (`ratio = 0.1258`)
- **Codec & Level**: `zstd` level `3`
- **Compression Time**: `23.7 ms`
- **Integrity**: Manifest Verify `OK` | SHA-256 Exact Match `True`

---

## Benchmark Results

Measured via `python benchmark.py` on a 2.33 MiB synthetic CSV log file:

| Mode | Codec | Level | Ratio | Throughput |
|---|---|---:|---:|---:|
| `fast` | `zstd` | 3 | `0.0454` | `30.09 MB/s` |
| `balanced` | `zstd` | 6 | `0.0446` | `22.53 MB/s` |
| `max` | `lzma` | 7 | `0.0313` | `1.72 MB/s` |

---

## Screenshots

### Dashboard
![Dashboard](assets/dashboard.png)

### Benchmark
![Benchmark](assets/benchmark.png)

### Tests
![Tests](assets/tests.png)

---

## How to Run

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Run the CLI
```bash
python -m dfc --help
```

### 3. Launch the Streamlit Dashboard
```bash
python -m streamlit run dashboard.py
```

---

## Tests

```bash
python -m pytest -q
```

**Status:** `4/4 passed` (`test_roundtrip_text`, `test_roundtrip_binary`, `test_empty_file`, `test_archive_folder`).
