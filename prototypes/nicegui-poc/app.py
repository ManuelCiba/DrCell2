"""DrCell2 NiceGUI proof-of-concept — THROWAWAY PROTOTYPE.

Not product code. Deliberately parked under ``prototypes/`` and excluded
from the package and the test suite. It exists to answer, with real
measurements on the development box (no browser available there):

  (a) does NiceGUI serve a page here at all (offscreen box, no browser)?
  (b) can it load a real DrCell recording via drcell2.analysis and
      render signals / a raster?
  (c) can an interactive control re-run an analysis action and update
      the view?
  (d) can progress/status be streamed for a longer computation?

Results and numbers: ``docs/nicegui-evaluation.md``.

Run:  python app.py   then open http://127.0.0.1:8770/
"""

from __future__ import annotations

import os
import sys
import time

# repo root = parent of this prototype directory (unless overridden)
REPO = os.environ.get(
    "DRCELL2_REPO",
    os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
sys.path.insert(0, REPO)

from nicegui import ui, run  # noqa: E402

from drcell2.analysis import (  # noqa: E402
    bursts as bursts_mod,
    drcell1_io,
    filtering,
    spikedetection,
    spikecontrast,
    synchrony,
)

TESTDATA = os.environ.get(
    "DRCELL2_TESTDATA",
    "/home/mc/Research/ObsidianVault/Projects/DrCell2/Testdata")

FILES = {
    "Labview TS (60ch, 180s, 9252 spikes)":
        f"{TESTDATA}/Labview-to-DrCell1/1-well_60el-per-well/000uM_180s_merged_TS.mat",
    "Lille TS (v7.3, 60ch, 300s)":
        f"{TESTDATA}/University_Lille_probably_MCS-format/TS/4DIV_38817_2022-02-20T01-57-23SC_16_10_2023_cortex_TS.mat",
    "Japan RAW (v7.3, 64ch, 25kHz, 30s slice 60-90s)":
        f"{TESTDATA}/Japan-to-DrCell1/01_pre_spon_RAW.mat",
}

_state: dict = {"rec": None}


# ---------------------------------------------------------------- views
def raster_options(rec, burst_spans=None):
    """ECharts option dict: spike raster (+ optional burst overlay)."""
    series = []
    spikes = rec.spikes
    n = min(rec.n_channels, 64)
    # one scatter series per channel is too heavy; one series with all points
    xs, ys = [], []
    for ch in range(n):
        s = spikes[ch]
        if len(s):
            xs.extend(s.tolist())
            ys.extend([ch + 1] * len(s))
    series.append({
        "type": "scatter", "name": "spikes",
        "symbolSize": 2,
        "itemStyle": {"color": "#67e8f9"},
        "data": list(zip(xs, ys)),
    })
    if burst_spans:
        bx, by = [], []
        for ch, a, b, _n in burst_spans:
            if ch >= n:
                continue
            bx.extend([a, b])
            by.extend([ch + 1, ch + 1])
        series.append({
            "type": "scatter", "name": "bursts",
            "symbolSize": 5,
            "itemStyle": {"color": "#fb7185"},
            "data": list(zip(bx, by)),
        })
    return {
        "animation": False,
        "backgroundColor": "#1e1e2e",
        "grid": {"left": 50, "right": 20, "top": 20, "bottom": 60},
        "tooltip": {"trigger": "item"},
        "xAxis": {"type": "value", "name": "t [s]", "min": 0,
                  "max": rec.duration, "scale": True},
        "yAxis": {"type": "value", "name": "electrode", "min": 0,
                  "max": n + 1},
        "dataZoom": [
            {"type": "inside", "xAxisIndex": 0},
            {"type": "slider", "xAxisIndex": 0, "height": 18,
             "bottom": 18, "backgroundColor": "#313244"},
        ],
        "legend": {"textStyle": {"color": "#cdd6f4"}},
        "series": series,
    }


def signal_options(rec, n_ch=8, n_pts=4000):
    """Decimated raw traces (only meaningful for RAW-loaded recordings)."""
    import numpy as np
    raw = rec.raw
    if raw is None:
        return None
    step = max(1, raw.shape[1] // n_pts)
    series = []
    t = np.arange(0, raw.shape[1], step) / rec.fs
    for ch in range(min(n_ch, raw.shape[0])):
        y = raw[ch, ::step]
        offset = 8 * (ch - (min(n_ch, raw.shape[0]) - 1) / 2)
        series.append({
            "type": "line", "showSymbol": False, "name": rec.el_names[ch],
            "lineStyle": {"width": 1},
            "data": list(zip(t.tolist(), (y + offset).tolist())),
        })
    return {
        "animation": False,
        "backgroundColor": "#1e1e2e",
        "grid": {"left": 50, "right": 20, "top": 20, "bottom": 30},
        "tooltip": {"trigger": "axis"},
        "xAxis": {"type": "value", "name": "t [s]"},
        "yAxis": {"type": "value", "name": "signal + offset"},
        "legend": {"textStyle": {"color": "#cdd6f4"}, "top": 0},
        "dataZoom": [{"type": "inside", "xAxisIndex": 0}],
        "series": series,
    }


def heatmap_options(matrix, title):
    import numpy as np
    m = np.asarray(matrix, dtype=float)
    data = [[i, j, float(m[i, j])] for i in range(m.shape[0])
            for j in range(m.shape[1])]
    return {
        "animation": False,
        "backgroundColor": "#1e1e2e",
        "title": {"text": title, "textStyle": {"color": "#cdd6f4"}},
        "grid": {"left": 60, "right": 80, "top": 30, "bottom": 60},
        "xAxis": {"type": "category", "data": [str(i) for i in range(m.shape[1])]},
        "yAxis": {"type": "category", "data": [str(i) for i in range(m.shape[0])]},
        "visualMap": {
            "min": float(np.nanmin(m)), "max": float(np.nanmax(m)),
            "calculable": True, "orient": "vertical", "right": 0,
            "top": "center", "textStyle": {"color": "#cdd6f4"},
            "inRange": {"color": ["#45475a", "#89b4fa", "#f38ba8"]},
        },
        "series": [{"type": "heatmap", "data": data}],
    }


def curve_options(deltas, values):
    return {
        "animation": False,
        "backgroundColor": "#1e1e2e",
        "grid": {"left": 60, "right": 20, "top": 20, "bottom": 40},
        "tooltip": {"trigger": "axis"},
        "xAxis": {"type": "log", "name": "Δ [s]"},
        "yAxis": {"type": "value", "name": "S(Δ)", "scale": True},
        "series": [{"type": "line", "showSymbol": False,
                    "data": list(zip([float(d) for d in deltas],
                                     [float(v) for v in values]))}],
    }




def set_echart_options(chart, opts):
    """NiceGUI 3.x: EChart.options is read-only; mutate in place + update()."""
    chart.options.clear()
    chart.options.update(opts)
    chart.update()

# ------------------------------------------------------------ analysis
def compute_bursts(spikes, algo, isi_s):
    """One real analysis action, re-run by the interactive controls."""
    t0 = time.time()
    if algo == "workflow (ISI threshold)":
        spans = bursts_mod.detect_bursts_workflow(spikes, isi_s)
    elif algo == "selinger (Otsu log-ISI)":
        spans = bursts_mod.bursts_selinger(spikes)[0]
    elif algo == "kapucu (CMA)":
        spans = bursts_mod.bursts_kapucu(spikes)[0]
    else:
        raise ValueError(algo)
    return spans, len(spans), time.time() - t0


def long_detection_pipeline(progress_cb, log_cb):
    """The real DrCell1 pipeline on the Japan RAW 30 s slice.

    Stage + per-channel progress, exactly the pattern the SSH/HPC backend
    would use for job-state streaming.
    """
    import numpy as np
    stages = []

    def stage(msg):
        stages.append((msg, time.time()))
        log_cb(f"[{time.time() - T_START:6.1f}s] {msg}")

    T_START = time.time()
    stage("load Japan RAW 30s slice (h5py partial read)")
    rec = drcell1_io.read_drcell_mat(FILES["Japan RAW (v7.3, 64ch, 25kHz, 30s slice 60-90s)"],
                                      time_range=(60.0, 90.0))
    progress_cb(0.05)
    stage(f"loaded {rec.n_channels} ch, {rec.duration:.0f}s")
    raw = rec.raw
    stage("cheby2 50 Hz high-pass filter")
    flt = filtering.cheby2_highpass(raw, rec.fs)
    progress_cb(0.35)
    stage("thresholds (per channel, spike-free-window RMS)")
    th = np.empty(raw.shape[0])
    for ch in range(raw.shape[0]):
        th[ch] = spikedetection.calculate_threshold(
            flt[ch:ch + 1], rec.fs)[0][0]
        if ch % 16 == 0 or ch == raw.shape[0] - 1:
            progress_cb(0.35 + 0.25 * (ch + 1) / raw.shape[0])
    stage("threshold crossing detection (per channel)")
    spikes, amps = [], []
    for ch in range(raw.shape[0]):
        s, a = spikedetection.detect_spikes_threshold(
            flt[ch:ch + 1], rec.fs, [th[ch]])
        spikes.extend(s)
        amps.extend(a)
        if ch % 16 == 0 or ch == raw.shape[0] - 1:
            progress_cb(0.60 + 0.40 * (ch + 1) / raw.shape[0])
    n = sum(len(s) for s in spikes)
    stage(f"done: {n} spikes on "
          f"{sum(1 for s in spikes if len(s))}/{raw.shape[0]} electrodes")
    return spikes, n, time.time() - T_START


# ------------------------------------------------------------- page UI
@ui.page("/")
async def index():
    ui.colors(primary="#89b4fa")

    # -- header / loader --------------------------------------------
    with ui.header().classes("items-center gap-4"):
        ui.label("DrCell2 — NiceGUI PoC").classes("text-lg font-bold")
        sel = ui.select(list(FILES), value=list(FILES)[0], label="recording",
                        with_input=True).classes("w-96")
        ui.button("Load", icon="play_arrow",
                  on_click=lambda: load_rec(sel.value))
    stats = ui.label("").classes("ml-4 text-sm")

    raster_chart = ui.echart({}).classes("w-full h-96")
    signal_chart = ui.echart({}).classes("w-full h-64")

    # -- interactive burst controls (requirement c) ------------------
    with ui.card().classes("w-full"):
        ui.label("Burst detection (re-runs a real analysis action)").classes("font-bold")
        with ui.row().classes("items-center gap-4"):
            algo = ui.select(["workflow (ISI threshold)",
                              "selinger (Otsu log-ISI)",
                              "kapucu (CMA)"],
                             value="workflow (ISI threshold)", label="algorithm")
            with ui.column().classes("gap-0"):
                isi_label = ui.label("ISI threshold [s]: 0.100")
                isi = ui.slider(min=0.01, max=0.30, step=0.005, value=0.10)
                isi.on_value_change(lambda e: isi_label.set_text(
                    f"ISI threshold [s]: {e.value:.3f}"))
            auto = ui.switch("auto-update", value=True)
            ui.button("Run", icon="refresh", on_click=lambda: rerun_bursts())
        burst_info = ui.label("").classes("text-sm")

    def rerun_bursts():
        rec = _state["rec"]
        if rec is None:
            burst_info.set_text("no recording loaded")
            return
        spans, n, dt = compute_bursts(rec.spikes, algo.value, isi.value)
        _state["bursts"] = spans
        set_echart_options(raster_chart, raster_options(rec, spans))
        burst_info.set_text(
            f"{n} bursts ({algo.value}, ISI {isi.value:.3f}s) "
            f"— computed in {dt * 1000:.0f} ms on this box")

    algo.on_value_change(lambda _: rerun_bursts() if auto.value else None)
    isi.on_value_change(lambda _: rerun_bursts() if auto.value else None)

    # -- synchrony matrix (the 2-D HTML advantage) --------------------
    with ui.card().classes("w-full"):
        ui.label("Pairwise synchrony (HTML matrix)").classes("font-bold")
        with ui.row():
            ui.button("Selinger CC matrix", on_click=lambda: run_cc())
            ui.button("Spike-Contrast curve (~15 s, blocking call)",
                      on_click=lambda: run_contrast())
        sync_chart = ui.echart({}).classes("w-full h-96")

        async def run_cc():
            rec = _state["rec"]
            if rec is None:
                return
            t0 = time.time()
            m = await run.io_bound(synchrony.selinger_cc_matrix,
                                   rec.spikes, rec.duration)
            set_echart_options(sync_chart, heatmap_options(m, "Selinger CC"))
            ui.notify(f"CC matrix in {(time.time() - t0) * 1000:.0f} ms")

        async def run_contrast():
            rec = _state["rec"]
            if rec is None:
                return
            with ui.spinner("dots", size="lg"):
                ui.notify("Spike-Contrast running (~15 s on 1 CPU here)…")
                t0 = time.time()
                res = await run.io_bound(spikecontrast.spike_contrast_curve,
                                         rec.spikes, rec.duration)
                deltas, values = res["bin_sizes_ms"], res["curve"]
            set_echart_options(sync_chart, curve_options(deltas, values))
            ui.notify(f"Spike-Contrast done in {time.time() - t0:.1f}s "
                      f"(S_max={float(res['s_max']):.3f})")

    # -- long computation with progress streaming (requirement d) -----
    with ui.card().classes("w-full"):
        ui.label("Long computation: full detection pipeline on Japan RAW "
                 "30 s slice (staged progress)").classes("font-bold")
        prog = ui.linear_progress(value=0.0, show_value=False).classes("w-full")
        plog = ui.log(max_lines=100).classes("w-full h-48")

        async def run_pipeline():
            prog.set_value(0.0)
            plog.clear()
            plog.push("starting worker thread…")

            def progress_cb(v):
                prog.set_value(v)

            def log_cb(msg):
                plog.push(msg)

            t0 = time.time()
            spikes, n, dt = await run.io_bound(
                long_detection_pipeline, progress_cb, log_cb)
            prog.set_value(1.0)
            plog.push(f"[{dt:6.1f}s] worker finished: {n} spikes")
            ui.notify(f"pipeline done in {dt:.1f}s — {n} spikes "
                      f"(GUI reference on this slice: 2983)")

        ui.button("Run pipeline", icon="science",
                  on_click=run_pipeline)

    # -- loading a recording ----------------------------------------
    async def load_rec(name):
        stats.set_text("loading…")
        path = FILES[name]
        t0 = time.time()
        kw = ({"time_range": (60.0, 90.0)}
              if "Japan" in name else {})
        rec = await run.io_bound(drcell1_io.read_drcell_mat, path, **kw)
        _state["rec"] = rec
        n_sp = sum(len(s) for s in rec.spikes)
        stats.set_text(
            f"{name}: {rec.n_channels} ch, {rec.duration:.0f}s, "
            f"{n_sp} spikes, fs {rec.fs / 1e3:.1f} kHz — "
            f"loaded in {time.time() - t0:.2f}s")
        set_echart_options(raster_chart, raster_options(rec))
        so = signal_options(rec) if rec.kind == "raw" else None
        if so:
            set_echart_options(signal_chart, so)
        rerun_bursts()

    # auto-load the small TS file so the page opens with a real recording
    await load_rec(list(FILES)[0])


# reload=False and show=False are REQUIRED for frozen/PyInstaller use
# (reload forks a watcher process, show opens a browser via webbrowser).
PORT = int(os.environ.get("DRCELL2_POC_PORT", "8770"))
ui.run(title="DrCell2 NiceGUI PoC", host="127.0.0.1", port=PORT,
       reload=False, show=False, native=False, favicon="🕊️")
