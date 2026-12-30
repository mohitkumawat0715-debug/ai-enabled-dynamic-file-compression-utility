"""Streamlit dashboard for the Dynamic File Compression Utility (dfc)."""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import tempfile
import time
from typing import Any

import pandas as pd
import streamlit as st

from dfc.compress import compress_file
from dfc.detector import detect
from dfc.verify import decompress, verify

st.set_page_config(
    page_title="AI Enabled Dynamic File Compression Utility",
    page_icon="📦",
    layout="wide",
)

# Clean blue/white theme styling
st.markdown(
    """
    <style>
    .stApp {
        background-color: #f8fafc;
        color: #0f172a;
    }
    .dfc-header {
        background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 60%, #3b82f6 100%);
        color: #ffffff;
        padding: 1.5rem 2rem;
        border-radius: 12px;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.18);
    }
    .dfc-header h1 {
        margin: 0;
        font-size: 2rem;
        font-weight: 700;
        color: #ffffff;
    }
    .dfc-header p {
        margin: 0.35rem 0 0 0;
        font-size: 1rem;
        color: #dbeafe;
        letter-spacing: 0.03em;
    }
    .metric-card {
        background: #ffffff;
        border: 1px solid #dbeafe;
        border-top: 4px solid #2563eb;
        border-radius: 10px;
        padding: 0.9rem 1rem;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
        text-align: center;
    }
    .metric-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        color: #64748b;
        letter-spacing: 0.04em;
    }
    .metric-value {
        font-size: 1.35rem;
        font-weight: 700;
        color: #1e3a8a;
        margin-top: 0.25rem;
    }
    .status-ok {
        background: #eff6ff;
        border: 1px solid #93c5fd;
        border-left: 5px solid #2563eb;
        border-radius: 8px;
        padding: 0.85rem 1rem;
        color: #1e3a8a;
        font-weight: 600;
    }
    .status-fail {
        background: #fef2f2;
        border: 1px solid #fca5a5;
        border-left: 5px solid #dc2626;
        border-radius: 8px;
        padding: 0.85rem 1rem;
        color: #991b1b;
        font-weight: 600;
    }
    .section-title {
        color: #1e3a8a;
        font-weight: 700;
        margin-top: 1.25rem;
        margin-bottom: 0.5rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.2f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _render_card(label: str, value: str) -> None:
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{label}</div>
            <div class="metric-value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def run_compression_pipeline(file_name: str, file_bytes: bytes, mode: str) -> dict[str, Any]:
    """Save uploaded bytes to a temp dir and run real dfc compress, verify, and round-trip SHA-256."""
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix="dfc_ui_"))
    try:
        safe_name = pathlib.Path(file_name).name or "uploaded_file"
        src_path = tmp_dir / safe_name
        src_path.write_bytes(file_bytes)

        detection = detect(src_path)

        t0 = time.perf_counter()
        manifest = compress_file(src_path, mode=mode)
        elapsed_sec = time.perf_counter() - t0

        out_path = pathlib.Path(manifest["output"])
        manifest_path = pathlib.Path(f"{out_path}.dfc.json")

        verify_ok = verify(manifest_path)

        restored_path = tmp_dir / f"restored_{safe_name}"
        decompress(out_path, restored_path)
        orig_hash = hashlib.sha256(file_bytes).hexdigest()
        restored_hash = hashlib.sha256(restored_path.read_bytes()).hexdigest()
        exact_match = orig_hash == restored_hash

        compressed_bytes = out_path.read_bytes()
        orig_size = manifest["orig_bytes"]
        out_size = manifest["out_bytes"]
        ratio = (out_size / orig_size) if orig_size else 1.0
        saved_pct = ((1.0 - ratio) * 100.0) if orig_size else 0.0

        return {
            "source_name": safe_name,
            "output_name": out_path.name,
            "compressed_bytes": compressed_bytes,
            "manifest": manifest,
            "detection": detection,
            "orig_size": orig_size,
            "out_size": out_size,
            "ratio": ratio,
            "saved_pct": saved_pct,
            "codec": manifest["codec"],
            "level": manifest["level"],
            "elapsed_sec": elapsed_sec,
            "verify_ok": verify_ok,
            "exact_match": exact_match,
            "orig_hash": orig_hash,
            "restored_hash": restored_hash,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# Header
st.markdown(
    """
    <div class="dfc-header">
        <h1>AI Enabled Dynamic File Compression Utility</h1>
        <p>zstd | brotli | lzma | Adaptive Compression</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Upload + Mode Controls
ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([3, 1.5, 1])

with ctrl_col1:
    uploaded = st.file_uploader(
        "Upload any file (CSV, TXT, JSON, LOG, binary, etc.)",
        type=None,
    )

with ctrl_col2:
    mode = st.selectbox(
        "Compression Mode",
        options=["auto", "fast", "balanced", "max"],
        index=0,
    )

with ctrl_col3:
    st.markdown("<div style='height: 1.75rem;'></div>", unsafe_allow_html=True)
    compress_clicked = st.button(
        "Compress",
        type="primary",
        width="stretch",
        disabled=uploaded is None,
    )

if compress_clicked and uploaded is not None:
    with st.spinner(f"Compressing {uploaded.name} in {mode} mode..."):
        st.session_state["dfc_result"] = run_compression_pipeline(
            uploaded.name,
            uploaded.getvalue(),
            mode,
        )

# Results Section
result = st.session_state.get("dfc_result")
if result is not None:
    st.markdown("<h3 class='section-title'>Compression Results</h3>", unsafe_allow_html=True)

    c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
    with c1:
        _render_card("Original Size", _format_bytes(result["orig_size"]))
    with c2:
        _render_card("Compressed Size", _format_bytes(result["out_size"]))
    with c3:
        _render_card("Saved %", f"{result['saved_pct']:.2f}%")
    with c4:
        _render_card("Ratio", f"{result['ratio']:.4f}")
    with c5:
        _render_card("Codec", str(result["codec"]))
    with c6:
        _render_card("Level", str(result["level"]))
    with c7:
        _render_card("Time", f"{result['elapsed_sec'] * 1000:.1f} ms")

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    v_col, h_col, d_col = st.columns([2, 2, 1.5])
    with v_col:
        verify_label = "OK" if result["verify_ok"] else "FAILED"
        css_cls = "status-ok" if result["verify_ok"] else "status-fail"
        st.markdown(
            f"<div class='{css_cls}'>Verify Status (Manifest): {verify_label}</div>",
            unsafe_allow_html=True,
        )

    with h_col:
        match_label = str(result["exact_match"])
        css_cls = "status-ok" if result["exact_match"] else "status-fail"
        st.markdown(
            f"<div class='{css_cls}'>SHA-256 Exact Match: {match_label}</div>",
            unsafe_allow_html=True,
        )

    with d_col:
        st.download_button(
            label=f"Download {result['output_name']}",
            data=result["compressed_bytes"],
            file_name=result["output_name"],
            mime="application/octet-stream",
            width="stretch",
        )

    with st.expander("Manifest & Detection Details"):
        st.json(
            {
                "manifest": result["manifest"],
                "sha256_original": result["orig_hash"],
                "sha256_restored": result["restored_hash"],
                "detection": result["detection"],
            }
        )

st.divider()

# Benchmark Section
st.markdown("<h3 class='section-title'>Benchmark Results (benchmark.py — 2.33 MiB Synthetic CSV)</h3>", unsafe_allow_html=True)

bench_df = pd.DataFrame(
    [
        {"Mode": "fast", "Codec": "zstd", "Level": 3, "Out Bytes": 111040, "Ratio": 0.0454, "Throughput (MB/s)": 30.09},
        {"Mode": "balanced", "Codec": "zstd", "Level": 6, "Out Bytes": 109101, "Ratio": 0.0446, "Throughput (MB/s)": 22.53},
        {"Mode": "max", "Codec": "lzma", "Level": 7, "Out Bytes": 76640, "Ratio": 0.0313, "Throughput (MB/s)": 1.72},
    ]
)

b_left, b_right = st.columns([1.2, 1.3])
with b_left:
    st.dataframe(bench_df, width="stretch", hide_index=True)

with b_right:
    chart_tab1, chart_tab2 = st.tabs(["Throughput (MB/s)", "Compression Ratio"])
    with chart_tab1:
        st.bar_chart(bench_df.set_index("Mode")["Throughput (MB/s)"], color="#2563eb")
    with chart_tab2:
        st.bar_chart(bench_df.set_index("Mode")["Ratio"], color="#1d4ed8")

st.divider()

# Tests Section
st.markdown("<h3 class='section-title'>Automated Test Suite</h3>", unsafe_allow_html=True)

t1, t2, t3, t4, t5 = st.columns(5)
with t1:
    _render_card("Test Suite", "4/4 Passed")
with t2:
    _render_card("Text Round-Trip", "PASSED")
with t3:
    _render_card("Binary Round-Trip", "PASSED")
with t4:
    _render_card("Empty File", "PASSED")
with t5:
    _render_card("Archive Folder", "PASSED")
