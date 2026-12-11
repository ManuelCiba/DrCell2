# DrCell2 GUI — design document (v0, skeleton round)

**Status:** proposal + working skeleton for discussion. Nothing here is final;
the skeleton is built so that every decision below is cheap to change.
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
|        Postprocessing | Export | Tools                                      |
| (each tab page = grid of action buttons; a button opens a pop-up)         |
+---------------+----------------------------------------------------------+
| sidebar       |  always-visible recording view (switchable):              |
|  Mode         |   1 Signal — all electrodes (1 s window)                   |
|  ○ Neuron     |   2 Signal — electrode rows, full recording, scrollable     |
|  ○ Cardio     |   3 Raster + overlays                                       |
|  View         |   4 Feature map (electrode-wise statistics, 2-D colormap)   |
|  y-scale      |                                                            |
|  Overlays     |                                                            |
|  Theme        |                                                            |
+---------------+----------------------------------------------------------+
| status bar: file | electrodes | fs | duration | mode | theme | last action |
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
5. **Postprocessing** — all spike-feature calculations: burst detection
   (DrCell1's literature set), network bursts, synchrony (Spike-Contrast,
   STTC, PySpike distances), connectivity (TSPE) + graph measures, and the
   full feature table (the Automated-Analysis feature set).
6. **Export** — TS/RAW export (`.mat`/NWB), feature table (xlsx/csv),
   figures.
7. **Tools** — Automated Analysis (the batch successor of DrCell1's last
   tab = `mea-drug-effect-workflow`), options, about.

*Deviation:* DrCell1 had 10 tabs (Data, Preprocessing, Threshold, Analysis,
Postprocessing, Spike Sorting, Export, Fileinfo, About, Tools). We fold
Threshold+Analysis into "Spike Detection" (they are one conceptual step),
Fileinfo into the status bar, About into Tools + menu. Fewer tabs, same
functionality, room for new ones.

### 2.3 The always-visible view (bottom area)

DrCell1's two view modes are kept 1:1 in spirit, and generalised:

* **Signal — all electrodes (1 s):** DrCell1 `radio_allinone`; 60 small
  traces, time slider. Unchanged.
* **Signal — electrode rows (full recording):** DrCell1
  `radio_fouralltime` (4 electrodes, whole signal) and the HD-MEA
  single-electrode mode are merged into one scrollable rows view: the
  canvas covers all N rows over the whole recording, and the viewport is
  fixed to exactly `rows_visible` rows (default 4 = DrCell1) at
  `row_height_px` (default 80) — an explicit, testable page setting
  (spinbox in the view's control row) instead of an accident of window
  height; the HD case is just N=1 with a bigger row. *Deviation:* one
  generalised view instead of three special-cased ones, with DrCell1's
  page size kept as a guaranteed default.
* **Raster + overlays (new, the visualisation focus):** raster with —
  * bursts (amber markers per electrode),
  * network bursts (violet bands),
  * spike-contrast (curve under the raster),
  * TSPE graph (connectivity matrix sketch under the raster; later: graph
    view on the MEA layout).
  Each overlay has a checkbox in the sidebar; they are what Manuel called
  "on the rasterplots the bursts, networkbursts, spike-contrast,
  tspe-graph".
* **Feature map (new):** 2-D colormap of a per-electrode feature on the MEA
  layout ("2D colormap for a selected feature showing electrode wise
  statistics"), feature chosen from a dropdown.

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
one more entry in the registry.

### 2.5 Neuron / Cardio mode

A radio pair in the sidebar (DrCell1 had Neuro/Cardio as separate launchers
from `DrCell.m`). Shared: Data, Preprocessing, Export, most Postprocessing.
Mode-specific: spike detection vs beat detection; the registry's `modes`
field filters buttons, so the tab set itself stays stable. Cardio features
are placeholders in this skeleton.

### 2.6 Theming

`drcell2/gui/theme.py`: four themes, one QSS each, matplotlib rcParams
updated together so plots follow the theme:

* **DrCell Classic (Light)** — *default*. DrCell1's highlight colours:
  button blue `#81E5F7`, "big button" teal `#32FEED` (from
  `Neuro/Neuro.m:72-74`) on a light surface.
* **DrCell Classic (Dark)** — same accents on dark.
* **Ubuntu (Light)** / **Ubuntu (Dark)** — Yaru-inspired: orange `#E95420`,
  aubergine `#772953`, Ubuntu dark greys. Colour values and proportions
  only — no Yaru assets are copied, so there is no licence question;
  DrCell's own accents remain the default.

Theme switcher in the sidebar + menu shortcuts (Ctrl+L light, Ctrl+D dark).

## 3. What is in the skeleton (and what is not)

Working now: window/tab/sidebar/status layout, 7 tabs, 20 registered
actions with parameter pop-ups (Run buttons log to the status bar — no
analysis is executed), Neuron/Cardio filtering, 4 themes, all four views
rendering a 60-electrode synthetic recording, headless screenshot mode
(`--gallery`).

Not wired yet (deliberately): real file I/O, real spike detection (incl.
STTW), bursts/network bursts/synchrony/TSPE computations, spike sorting,
export. Next round: port readers (`read_mat` etc.), then DrCell threshold
detection with golden-file tests (validation plan:
[`docs/numerics-validation.md`](numerics-validation.md)), then STTW (see
`docs/sttw-check.md` for the fidelity points to respect).

## 4. Repository layout

```
drcell2/            Python package (the port; GUI skeleton now)
  gui/app.py        main window + CLI (python -m drcell2.gui)
  gui/theme.py      themes/QSS
  gui/views.py      the four central views
  gui/actions.py    action registry + parameter pop-ups
  requirements.txt runtime deps (PySide6-Essentials, numpy, matplotlib)
docs/gui-design.md  this document
docs/sttw-check.md  STTW vs Lieb et al. 2017 fidelity check
docs/numerics-validation.md  golden-file validation plan (MATLAB↔Python parity)
docs/screenshots/  demo screenshots (all views/themes)
Cardio/ Neuro/ shared/ DrCell.m   MATLAB DrCell1 — untouched reference
```
