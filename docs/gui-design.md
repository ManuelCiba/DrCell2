# DrCell2 GUI — design document (v1, round 2)

**Status:** proposal + working skeleton for discussion. Nothing here is final;
the skeleton is built so that every decision below is cheap to change.
Round 2 (this document): `drcell-dark` default theme, "Mauve" replaces the
Ubuntu-inspired theme (pink/purple, no orange), the recording view becomes a
**plot-style dropdown** driven by a registry, and the "Postprocessing" tab is
renamed **Feature calculation** with one button per detection variant plus a
"plot" checkbox per button.
**Companion documents:** [`docs/sttw-check.md`](sttw-check.md) (STTW vs
Lieb et al. 2017), [`docs/numerics-validation.md`](numerics-validation.md)
(golden-file validation plan for the MATLAB→Python port),
[`drcell2/README.md`](../drcell2/README.md) (how to run).

---

## 1. Framework recommendation: Python (PySide6), not MATLAB App Designer

**Recommendation: port DrCell2 to Python with PySide6/Qt.**

| Criterion | MATLAB App Designer / uifigure | Python + PySide6 |
|---|---|---|
| Reuse of DrCell1 code | all 492 `.m` files keep running | MATLAB code becomes the *spec*; the scientifically central subset already exists in Python (`mea-drug-effect-workflow`: PySpike, elephant TSPE, bctpy, burst/network-burst features) |
| Portability audit (2026-12-11) | — | **nothing in DrCell1 is MATLAB-locked**: the Axion `.spk` reader is the MIT-licensed pure-MATLAB AxionFileLoader (py-mea-span parses `.spk` in pure Python), `.mcd` needs the same external conversion in both languages, cSPIKE mex → PySpike, BCT → bctpy |
| Who maintains it | Manuel (alone) | the workgroup is switching to Python anyway; Manuel's current production workflow *is* Python (`mea-drug-effect-workflow`) |
| SoftwareX publication / distribution | needs a MATLAB licence or the ~500 MB MATLAB Runtime; App Designer apps are awkward to distribute via pip/conda | `pip install drcell2` (or conda); standard for SoftwareX tools; testable in CI |
| Modern theming (dark/light, Ubuntu-like) | uifigure supports only partial theming; no full CSS-like styling; dark mode is fragile per-component | Qt Style Sheets give complete control; 4 themes shipped in this skeleton (incl. two Ubuntu/Yaru-inspired palettes — colour values only, no theme assets copied, so no licensing question) |
| Interactivity/perf for big recordings | good | good (Qt); pyqtgraph can replace matplotlib for the scrolling raw views later if needed |
| Cost of the switch | — | the interactive GUI (11.5 k-line `Neuro.m`) and bit-exact numerics of spike re-detection must be re-implemented and validated (golden-file tests against `_RAW.mat`/`_TS.mat`) |

**Honest trade-off.** Staying in MATLAB preserves 492 working files and
Manuel's fastest prototyping loop, and MATLAB code *is* the ground truth for
behaviour parity. But the audit found no hard MATLAB-only dependency, the lab
is moving to Python, and Manuel's two explicit wishes — modern Ubuntu-like
dark/light theming and publishability — are materially easier in Qt. The real
cost is port + validation effort (estimated L in the audit for a full clone,
M for the minimal inspection tool), and that cost is paid incrementally: the
GUI skeleton now, readers/features next, MATLAB files kept in-repo as the
reference implementation.

**Alternatives considered and rejected:**
*Streamlit/web* — nice looks, but poor fit for interactive exploration of
multi-GB raw data and desktop file access; *napari* — image-centric, not
signal/raster-centric; *MATLAB uifigure* — see table.

**Plotting:** matplotlib now (publication-quality figures, theme-aware
rcParams). If the "electrode rows over the whole recording" view feels
sluggish with real data, swap in pyqtgraph for that view only — the view
classes are isolated for exactly this reason.

## 2. GUI organisation

### 2.1 Window layout

```
+--------------------------------------------------------------------------+
| menu: File / View / Help                                                  |
+--------------------------------------------------------------------------+
| tabs:  Data | Preprocessing | Spike Detection | Spike Sorting |            |
|        Feature calculation | Export | Tools                                |
| (each tab page = grid of action buttons; a button opens a pop-up;         |
|  plottable buttons have a "plot" checkbox -> active recording view)       |
+---------------+----------------------------------------------------------+
| sidebar       |  always-visible recording view (plot-style dropdown):   |
|  Mode         |   1 Raw signals — all electrodes (1 s window)           |
|  ○ Neuron     |   2 Raw signals — electrode rows, full recording         |
|  ○ Cardio     |   3 Raster plot                                          |
|  Plot style   |   4 Pairwise synchrony (matrix, algorithm selectable)    |
|  y-scale      |   5 Spike-contrast                                       |
|  Overlays     |   6 Connectivity graph (TSPE + network measures)          |
|  Theme        |   7 Feature map (electrode-wise statistics, 2-D colormap) |
+---------------+----------------------------------------------------------+
| status bar: file | electrodes | fs | duration | mode | theme | results  |
+--------------------------------------------------------------------------+
```

### 2.2 Tab list, order and contents

The order follows the analysis pipeline, which is also the order a new user
learns the tool in. Deviations from DrCell1 are marked.

1. **Data** — import (DrCell `.mat`, Axion `.spk`, MCS `.h5`, 3Brain
   `.brw/.bxr`, Intan `.rhd`) *and* all file conversion (Axion/6-well/
   split-raw). *Deviation:* DrCell1 mixed conversion buttons into the Data
   tab next to import; we keep them here but grouped in a "Conversion"
   section — they are the same job ("get data into DrCell format"), and
   splitting them off (DrCell1 also had them in Tools) made tabs redundant.
   File info moved from a tab to the status bar (always visible).
   DrCell1's "Neuro/Cardio Analysis" quick-run buttons stay on this tab
   (they are the "do everything" entry point).
2. **Preprocessing** — filtering (50 Hz band-stop etc.), bad-electrode
   management (invert/zero/exclude), 6-well chamber selection.
3. **Spike Detection** — DrCell threshold detection (Nick 2013), bare
   STTW/SWTTEO (published parameters from Lieb et al. 2017), dynamic
   threshold, and the DrCell1 "combined" (threshold ∩ STTW, lab-tuned)
   mode as a *separately named* action — the combined ensemble is
   lab work, not the paper's method (details: `docs/sttw-check.md`).
   Cardio mode replaces this tab's content with beat detection.
4. **Spike Sorting** — placeholder, as requested. Two entries: an automated
   sorter and manual curation. Recommended candidate for the automated slot:
   **SpikeInterface** wrappers around established unsupervised sorters
   (Tridesclous, MountainSort4, SpyKING CIRCUS 2) — established, maintained,
   and callable headless. DrCell1's own wavelet-feature + PCA + k-means with
   manual cluster editing remains the manual-curation path.
5. **Feature calculation** *(renamed from "Postprocessing" — round 2; the
   tab computes features, and Manuel's production workflow
   `mea-drug-effect-workflow` calls this step feature calculation)* —
   burst detection as **one button per variant** (see §2.4.1), network
   bursts likewise, synchrony measures (Selinger CC, ISI-/SPIKE-distance,
   SPIKE-sync, ARI-SPIKE, STTC), Spike-Contrast, connectivity (TSPE) +
   graph measures, and the full feature table (the Automated-Analysis
   feature set). Every plottable action carries a "plot" checkbox that
   sends its result to the currently active recording view (§2.3).
6. **Export** — TS/RAW export (`.mat`/NWB), feature table (xlsx/csv),
   figures.
7. **Tools** — Automated Analysis (the batch successor of DrCell1's last
   tab = `mea-drug-effect-workflow`), options, about.

*Deviation:* DrCell1 had 10 tabs (Data, Preprocessing, Threshold, Analysis,
Postprocessing, Spike Sorting, Export, Fileinfo, About, Tools). We fold
Threshold+Analysis into "Spike Detection" (they are one conceptual step),
Fileinfo into the status bar, About into Tools + menu. Fewer tabs, same
functionality, room for new ones.

### 2.3 The always-visible view (bottom area): plot-style registry

Round 2 reorganised the recording view exactly as Manuel described: the
sidebar dropdown selects a **plot style** from an extensible registry
(`drcell2/gui/plotstyles.py` — one `PlotStyle` entry per style, same
pattern as the action registry):

* **Raw signals — all electrodes (1 s):** DrCell1 `radio_allinone`; 60 small
  traces, time slider. Unchanged. *Overlays: detected spikes, bursts,
  network bursts.*
* **Raw signals — electrode rows (full recording):** DrCell1
  `radio_fouralltime` (4 electrodes, whole signal) and the HD-MEA
  single-electrode mode are merged into one scrollable rows view: the
  canvas covers all N rows over the whole recording, and the viewport is
  fixed to exactly `rows_visible` rows (default 4 = DrCell1) at
  `row_height_px` (default 80) — an explicit, testable page setting
  (spinbox in the view's control row) instead of an accident of window
  height; the HD case is just N=1 with a bigger row. *Deviation:* one
  generalised view instead of three special-cased ones, with DrCell1's
  page size kept as a guaranteed default. *Same overlays as the 1 s view.*
* **Raster plot:** spike raster over the whole recording. *Overlays: one
  per computed burst/network-burst variant* — e.g. "Bursts, ISI_max =
  100 ms" vs "… 1000 ms" side by side, each in its own colour. This
  replaces round 1's fixed four-checkbox overlay set: an algorithm with
  different parameters is a *different result*, and the raster can show
  several of them for comparison.
* **Pairwise synchrony (matrix):** 2-D electrode-by-electrode matrix; the
  measure is selected in the view (Selinger CC, ISI-distance,
  SPIKE-distance, SPIKE-sync, ARI-SPIKE, STTC — the measure list of
  `mea-drug-effect-workflow`).
* **Spike-contrast:** the one style with a single option — two diagrams:
  the binned spike train over time at the optimal bin size (fits the
  raster's x-axis) and the synchrony curve over bin size (different
  x-axis than the raster).
* **Connectivity graph:** TSPE now (other graph algorithms later), plus
  complex network measures and delays displayed alongside.
* **Feature map:** 2-D colormap of a per-electrode feature on the MEA
  layout ("2D colormap for a selected feature showing electrode wise
  statistics"), feature chosen from a dropdown.

**Result store + overlay panel.** Analysis runs store `FeatureResult`
objects (id, label, kind, data) in the main window's result store. The
sidebar's overlay panel lists one checkbox per available result whose
*kind* matches the active style's `overlay_kinds` — additive styles
(raster, raw signals) draw all enabled results; single-result styles
(matrices, graphs) show the newest enabled one (radio-like behaviour).
Running a feature calculation with its "plot" checkbox ticked stores the
result and enables it in the currently active view; if that style cannot
show the result kind, a status-bar hint names the styles that can (no
automatic style switch — Manuel asked for "plotted into the *currently
active* recording view").

The view area is *below* the tabs and always visible, exactly like DrCell1
— this is the core idea of DrCell and it works; we only extend what can be
shown in it.

### 2.4 Extensibility: tabs hold buttons, buttons open pop-ups

Exactly as Manuel proposed. Each tab page is a grid of buttons generated
from an **action registry** (`drcell2/gui/actions.py`): one
`ActionSpec` per action = id, title, tab, section, modes, parameter list,
run-callback. The button opens a `QDialog` with a form generated from the
parameter specs. Adding an algorithm = adding one registry entry (+
implementation); no tab layout is touched, no window code changes.
Mode-specific entries (e.g. cardio beat detection) are filtered by the
Neuron/Cardio switch. DrCell1's fixed "one threshold method" toolbar becomes
one more entry in the registry. `plottable` actions get a small "plot"
checkbox next to their button that routes the run result into the
currently active recording view (§2.3).

#### 2.4.1 Detection variants: same algorithm, different parameters

Manuel's round-2 insight: burst and network-burst detection come in
*variants* — the same algorithm with different parameters (his production
pipeline uses `bursts_100ms` and `bursts_1000ms`), and more algorithms
will be added later (DrCell1 already has Selinger and Kapucu). Therefore
the **detection-variant registry** (`drcell2/gui/detection.py`) generates
one button per variant:

* **Preset variants** (defaults from `mea-drug-effect-workflow`,
  `script_2_1_calc_bursts.py` / `script_2_2_calc_networkbursts.py`):
  `bursts_100ms` (ISI_max = 100 ms, min 3 spikes, min burst rate
  0.05 Hz), `bursts_1000ms` (ISI_max = 1000 ms, min 3 spikes, min burst
  rate 0.005 Hz), and the matching network-burst variants
  `network_bursts_100ms` / `network_bursts_1000ms` (per-channel bursts
  merged by event overlap; ≥ 3 simultaneously bursting electrodes,
  ≥ 0.1 s duration). Each button opens its parameter dialogue
  pre-filled; editing the parameters yields a separate `…_custom`
  result so both can be overlaid.
* **Custom variants**: "Burst detection (custom parameters)…" and
  "Network bursts (custom parameters)…" — the dialogue adds an
  *algorithm* chooser. The ISI-threshold/event-overlap family runs
  (demo port of Manuel's production code, on the synthetic demo
  recording — not yet golden-file validated); every other DrCell1
  algorithm (Selinger, Kapucu, Baker, Wagenaar, Cocatre-Zilgien,
  Jungblut, TAM; Chiappalone, Pasquale, Jimbo) is listed but reports
  "port pending" instead of pretending to run. When one is ported, it
  gets its parameter schema and joins the registry — a preset button is
  then one `DetectionVariant` entry away.

Adding a variant = one registry entry; the button, dialogue, run
callback, result plumbing and the plot checkbox are generated
automatically.

### 2.5 Neuron / Cardio mode

A radio pair in the sidebar (DrCell1 had Neuro/Cardio as separate launchers
from `DrCell.m`). Shared: Data, Preprocessing, Export, most Feature
calculation.
Mode-specific: spike detection vs beat detection; the registry's `modes`
field filters buttons, so the tab set itself stays stable. Cardio features
are placeholders in this skeleton.

### 2.6 Theming

`drcell2/gui/theme.py`: four themes, one QSS each, matplotlib rcParams
updated together so plots follow the theme:

* **DrCell Classic (Dark)** — *default (round 2, Manuel's request)*.
  DrCell1's highlight colours: button blue `#81E5F7`, "big button" teal
  `#32FEED` (from `Neuro/Neuro.m:72-74`) on a dark surface. The selected
  theme persists across sessions (`gui/settings.py`, a tiny JSON store
  instead of QSettings so it works in stripped containers too).
* **DrCell Classic (Light)** — same accents on a light surface.
* **Mauve (Light)** / **Mauve (Dark)** — the round-1 "Ubuntu" themes,
  reworked per Manuel's round-2 request: **no orange at all, pink/purple
  only**, and a non-trademarked name. Accents: orchid purple `#8d55b0` /
  `#c77bd9`, magenta pink `#a84d97` / `#f2a0d5`; the Yaru orange
  `#E95420` is gone completely (a test asserts that every accent hue
  lies in the pink/purple band 250°-340°).

Readability is enforced by a unit test, not by eyeballing:
`test_theme_contrast` asserts WCAG AA (contrast ratio ≥ 4.5:1) for every
text/background pair of all four themes (text, muted text, text on
accent buttons, plot text) — measured, not assumed.

Theme switcher in the sidebar + menu shortcuts (Ctrl+L light, Ctrl+D
dark).

## 3. What is in the skeleton (and what is not)

Working now: window/tab/sidebar/status layout, 7 tabs, 30 registered
actions with parameter pop-ups (Run buttons log to the status bar), the
round-2 plot-style dropdown (7 styles) with the result store + dynamic
overlay panel, "plot into current view" checkboxes, the detection-variant
registry (burst/NB presets + custom slots; the ISI-threshold and
event-overlap demo ports actually run on the synthetic demo recording),
Neuron/Cardio filtering, 4 themes with `drcell-dark` default +
persistence, all seven views rendering a 60-electrode synthetic
recording, headless screenshot mode (`--gallery`).

**Round 2.1 — the real portation (running on Manuel's test data):**

* `drcell2/analysis/` — GUI-independent ports of the DrCell1 numerics:
  `read_mat.m` (RAW/TS, MATLAB v7 + v7.3/HDF5, partial loads for the
  gigabyte RAW files, lazy amplitude-stem reconstruction for TS),
  `bandstop.m` (causal 50 Hz Chebyshev-II high-pass),
  `calculateThreshold.m` + `spikedetection.m` (threshold + crossing-run
  detection), `burstdetection.m` (ISImax / Selinger / Kapucu),
  the mea-drug-effect-workflow burst + network-burst semantics,
  Selinger CC + STTC (production ports) and PySpike matrices, and a
  native Spike-Contrast curve.  Fidelity notes per function:
  [`docs/numerics-validation.md`](numerics-validation.md) §0.
* The Data tab's **Import recording** loads real `_RAW.mat` / `_TS.mat`
  files (time window + channel subset for large RAWs); Preprocessing →
  **Filter** and Spike Detection → **DrCell threshold detection** run
  the real ports in place; Feature calculation's burst variants
  (100/1000 ms, **Selinger, Kapucu**, custom), the synchrony measures
  and Spike-Contrast compute on whatever recording is loaded.  CLI:
  `python -m drcell2.gui --load <file> [--load-start S --load-end S
  --load-channels "1-16"]`.
* Views follow the recording's electrode layout (MCS 60-grid, sequential
  64ch, 16ch wells) instead of assuming the 60-electrode grid; the
  rows view decimates adaptively to stay interactive on 10 kHz ×
  minutes data.
* Real-data end-to-end (test recordings from the vault, ~30 s on
  1 CPU): Japan RAW 60-90 s (64ch, 25 kHz) → filter → 2983 spikes on
  61/64 electrodes → 236 bursts @100 ms / 143 @1000 ms → network
  bursts; Labview TS (60ch, 180 s) → 851/41 bursts + network bursts,
  Selinger CC, STTC, ISI-distance, Spike-contrast; Lille TS (v7.3).
  Screenshots: `docs/screenshots/realdata_*.png`.

Still not wired (honest scope): golden-file validation against MATLAB
(the plan in `numerics-validation.md` is the required next step), STTW
detection, dynamic thresholds, TSPE connectivity + complex network
measures (placeholder), the remaining DrCell1 burst/NB algorithms
(Baker, Cocatre-Zilgien, Jungblut, Wagenaar, TAM; Chiappalone,
Pasquale, Jimbo — listed in the custom dialogs as "port pending"),
vendor readers (Axion .spk, MCS .h5, 3brain .brw), spike sorting,
export. Next round: port readers (`read_mat` etc.), then DrCell
threshold detection with golden-file tests (validation plan:
[`docs/numerics-validation.md`](numerics-validation.md)), then STTW
(see `docs/sttw-check.md` for the fidelity points to respect).

## 4. Repository layout

```
drcell2/            Python package (the port; GUI skeleton + real numerics)
  analysis/         GUI-independent ports of the DrCell1 numerics
    drcell1_io.py    read_mat.m port (RAW/TS, v7 + v7.3, partial loads)
    filtering.py     bandstop.m port (causal Chebyshev-II high-pass)
    spikedetection.py calculateThreshold.m + spikedetection.m ports
    bursts.py        burstdetection.m (ISImax/Selinger/Kapucu) + workflow
    synchrony.py     Selinger CC, STTC, PySpike matrices
    spikecontrast.py native Spike-Contrast curve (Ciba et al.)
  gui/app.py        main window + CLI (python -m drcell2.gui)
  gui/theme.py      themes/QSS (drcell-dark default, Mauve)
  gui/settings.py   tiny JSON settings store (theme persistence)
  gui/plotstyles.py plot-style registry + FeatureResult
  gui/views.py      the central recording views (7 styles)
  gui/actions.py    action registry + parameter pop-ups
  gui/detection.py  detection-variant registry (bursts, network bursts)
  requirements.txt runtime deps (PySide6-Essentials, numpy, scipy,
                   h5py, pyspike, matplotlib)
  tests/test_smoke.py      headless smoke + real-data GUI tests
  tests/test_analysis.py  numerics tests (synthetic + real recordings)
docs/gui-design.md  this document
docs/sttw-check.md  STTW vs Lieb et al. 2017 fidelity check
docs/numerics-validation.md  golden-file validation plan (MATLAB↔Python parity)
docs/screenshots/  demo screenshots (all views/themes)
Cardio/ Neuro/ shared/ DrCell.m   MATLAB DrCell1 — untouched reference
```
