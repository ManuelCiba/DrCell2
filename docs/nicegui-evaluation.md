# NiceGUI evaluation for DrCell2 — local browser app, PyInstaller, local-vs-HPC compute

**Date:** 2026-12-16 · **Status:** design evaluation with a working proof-of-concept ·
**Author:** project agent · **Task:** Manuel's TODO *"what about using NiceGUI for
DrCell2? would be nice if the app can be distributed as a local app (PyInstaller)
and run in the local browser, with the calculations locally or optionally via SSH
on our HPC"*

**TL;DR (paste-ready):** NiceGUI is technically feasible for DrCell2 and
PyInstaller packaging **works** — I built a throwaway prototype
([`prototypes/nicegui-poc/`](../prototypes/nicegui-poc/)) that serves a real
recording (60 ch / 9252 spikes) from `drcell2.analysis`, re-runs burst detection
from interactive controls, and streams staged progress for a full detection
pipeline, then froze it with PyInstaller: **one-folder 316 MB (ready in 2.0 s,
serves the page over HTTP) and one-file 119 MB (3.9 s incl. self-extraction)**,
both verified over HTTP *and* over the socket.io WebSocket channel a real
browser would use; the only hidden imports needed were the four known
`pyspike.cython.*` backends, everything else (Quasar/Vue/ECharts static assets,
uvicorn, websockets) was collected automatically by PyInstaller's
`hook-nicegui`. Local-vs-HPC compute needs a small `ComputeBackend`
abstraction around the already GUI-independent `analysis/` package — the local
side is essentially free (thread pool, already proven in the PoC), the SSH side
is ~4–7 days (staging/sbatch/polling/cancel) and works fine *except* live
plotting of remote intermediates, which no design gives you. **My
recommendation: stay with the PySide6 desktop GUI for now and build the
compute-backend abstraction as its own item — switch to NiceGUI (or add it as
a second front end) only when you actually want the browser as your primary
UI; the PoC proves that switch stays cheap later.** What the decision hinges
on is at the end (§6).

---

## 1. Questions for Manuel (things I did not decide)

1. **Is the browser the UI you want to *use yourself*, or only a distribution
   convenience?** The PyInstaller route from PR #4 already gives you a
   double-clickable app on all three OSes; NiceGUI's genuinely new capability
   is *install-free* access in a browser (collaborators, demo machine, tablet)
   and a natural home for HPC job-status UI. If it is the former, a full port
   (§5, option b) is justified *now* — the Qt GUI is only ~3.5k lines and two
   weeks old, so a port will never be cheaper. If it is the latter, option (c)
   or (a) + backend is better value.
2. **Does your workstation see the same filesystem as the HPC** (NFS/Lustre
   mount of your data directories), and is the HPC scheduler SLURM (`sbatch`)?
   This decides the SSH backend's staging design (§4.2): with a shared mount,
   nothing is ever copied and the backend is nearly trivial.
3. **HPC-side software policy:** can you create a conda env with
   numpy/scipy/h5py/pyspike on the cluster (preferred), or must everything be
   shipped as a static bundle?

---

## 2. What was actually built and verified (and what was not)

Everything in this section was executed on the development sandbox (Linux,
Python 3.10.22, **NiceGUI 3.19.0**, **PyInstaller 6.22.3**, same
system-python scientific stack the analysis tests use; `nproc` reports 4 CPUs
on that box). The prototype deliberately lives **outside** the product tree,
under `prototypes/nicegui-poc/` (marked THROWAWAY, not part of the test suite).

### 2.1 The prototype

`app.py` (≈380 lines) implements:

| Requirement | Implementation |
|---|---|
| (a) serves a page | one `@ui.page("/")`, header + recording selector |
| (b) real recording → view | auto-loads the Labview TS recording (60 ch, 180 s, 9252 spikes) via `drcell1_io.read_drcell_mat` and renders an **interactive ECharts raster** (scatter + dataZoom) plus a decimated signal view for RAW files |
| (c) interactive control re-runs an action | **ISI-threshold slider** and **algorithm selector** (workflow / Selinger / Kapucu) re-run `detect_bursts_workflow` / `bursts_selinger` / `bursts_kapucu` on change and update the raster overlay + stats label |
| (d) progress streaming for a long computation | "Run pipeline" executes the **full DrCell1 detection pipeline on the Japan RAW 30 s slice** (h5 partial load → Cheby-II 50 Hz filter → per-channel thresholds → per-channel detection) in a worker thread via `run.io_bound`, streaming stage lines into a log element and per-channel fractions into a linear progress bar |
| bonus | Selinger-CC matrix as an ECharts **heatmap** and the 15 s Spike-Contrast curve as a blocking-call example (spinner + notify) |

### 2.2 Verified results (real numbers, this box)

| Measurement | Unfrozen (`python app.py`) | Frozen one-folder | Frozen one-file |
|---|---|---|---|
| time to listening (process start → port answers) | **1.93 s** | **1.99 s** | **3.89 s**¹ |
| cold `GET /` (full page build incl. recording load) | 0.24 s | 0.20 s | 0.16 s |
| warm `GET /` | 0.08 s | 0.08 s | — |
| page HTML size | 182,239 B | 182,239 B | 182,239 B |
| recording + raster embedded in that HTML | yes | yes | yes |
| static asset (quasar.umd.prod.js, 503 KB) | 8 ms | — | — |
| socket.io WebSocket handshake (browser protocol) | **PASS** | **PASS** | **PASS** |
| RSS after serving pages | 163–169 MB | 169 MB | 171 MB (parent+child) |

¹ one-file self-extracts; the sandbox's `/tmp` is mounted `noexec`, so
`TMPDIR` had to point at an exec-allowed directory — the same sandbox quirk
as the Qt build in PR #4, not a NiceGUI problem.

The pipeline produced **2983 spikes on 61/64 electrodes** — exactly the
reference number from the Qt GUI on the same slice. Burst counts: 853
(ISI 100 ms, no rate filter; the GUI's `bursts_100ms` preset with
`min_burst_rate_hz=0.05` gives 851 — same attribution as the portation
report). Spike-Contrast on the Labview file: 15.5 s single blocking call —
long enough to demonstrate the indeterminate-progress pattern.

Interaction was verified **without a browser** using NiceGUI's own simulation
layer (`nicegui.testing`): `test_headless.py` opens the page as a simulated
user, changes the slider, switches the algorithm, clicks "Run pipeline" and
asserts on the streamed state — **5/5 PASS** (recording loaded; initial burst
action; slider re-run 0.02–0.06 s; algorithm switch 0.03–0.24 s; pipeline with
streamed progress 2.8–7.4 s depending on cache warmth). Additionally
`test_socketio.py` connects with a real `python-socketio` client, performs the
NiceGUI WebSocket handshake with the `client_id` from the served HTML and
succeeds — that is the exact channel a real browser uses after page load.
`ui.pyplot` (server-side matplotlib → PNG) was also checked to build without
error, so the existing matplotlib figure code is portable as a fallback for
view styles that are painful in ECharts.

**Not verified (honest limits):**

- **Rendering inside a real browser** — the sandbox has no browser. Everything
  above is server-side evidence (embedded element tree, WebSocket handshake,
  headless user simulation). Vue/Quasar/ECharts *pixels* were never seen by
  anyone in this evaluation. This is the single biggest residual risk and is
  exactly what Manuel should check by running the PoC himself (§ "how to run"
  in the prototype README — one command).
- `show=True` (auto-opening the user's browser via `webbrowser`) — stdlib
  call, not testable here.
- `native=True` mode (pywebview desktop shell) — deliberately **not** tested;
  it would add the pywebview/hidden-import fragility the evaluation was asked
  to avoid, and `native=False` + `show=True` gives the same UX with fewer
  moving parts.
- Windows/macOS builds — PyInstaller still means one build per OS (unchanged
  from PR #4); nothing NiceGUI-specific was tested there.
- Multi-tab state isolation: the PoC uses a module-global `_state` — fine for
  a single user, but a real app must hold recording state in page scope
  (each browser tab gets its own page instance). Noted as a porting task, not
  a blocker.

### 2.3 NiceGUI 3.x reality check (API, not README)

Things the README glosses over that actually bit during the PoC — all fixed
in-tree, listed so a real port can budget for them:

1. `ui.slider(..., label=...)` — **no `label` kwarg** in 3.19 (`TypeError` at
   page build); labels must be separate `ui.label`s or Quasar props.
2. `EChart.options` is a **read-only property**; you mutate the dict in place
   and call `.update()`, or replace `chart._props['options']`. (Documented as
   "change the options property", which reads like assignment.)
3. `nicegui.testing.user_simulation(main_file=...)` (and the pytest `user`
   fixture built on it) currently trips a script-mode guard for `@ui.page`
   apps in 3.19 ("ui.page cannot be used in NiceGUI scripts…") —
   `nicegui_reset_globals` leaves `core.script_mode` set. Workaround used
   here: replicate the fixture's internals without the reset context (see
   `test_headless.py`). Worth an upstream issue if we adopt NiceGUI.
4. `UserInteraction` has no `set_value()`; values are set via
   `element.value = x` inside `with user.client:` (which fires the
   `on_value_change` handlers), and `click()` is not awaitable.
5. `run.io_bound` returns `None` (not raising) when the call is cancelled /
   the app shuts down — handlers must tolerate that.

Nothing of this is disqualifying; it is the usual tax of a fast-moving
framework, and the headless test harness we would get in exchange
(`nicegui.testing`) is *better* than what the Qt app has (no offscreen
platform, no libGL, no XDG noise — the smoke suite's main fragility).

---

## 3. Packaging — the decisive question

**Verdict: a NiceGUI app survives PyInstaller on this machine, with fewer
manual interventions than the Qt build needed.**

| | one-folder | one-file |
|---|---|---|
| build wall time | 3 m 34 s | +≈1 min (analysis cached) |
| artifact size | **316 MB** | **119 MB** |
| start to first byte (listening) | 1.99 s | 3.89 s |
| serves page over HTTP | yes (182 KB, recording embedded) | yes |
| socket.io handshake | PASS | PASS |

For comparison (same repo, different day, PR #4): Qt one-folder 328 MB /
4.6 s start; Qt one-file 126 MB / 10.7 s start. The NiceGUI app is in the
same weight class — the bulk in *both* cases is numpy/scipy/h5py/pyspike,
not the GUI toolkit.

What it took, concretely (`prototypes/nicegui-poc/poc.spec`):

- **Static assets:** *nothing manual*. `pyinstaller-hooks-contrib` ships
  `hook-nicegui.py`, which `collect_data_files('nicegui')` — the 8.8 MB of
  Quasar/Vue/ECharts files land in `_internal/nicegui/static` automatically.
  (`hook-uvicorn.py` and `hook-websockets.py` also exist.)
- **Hidden imports:** only the four `pyspike.cython.*` backends — the *same*
  trap already pinned in `drcell2.spec` (silent ~100× pure-Python fallback).
  No uvicorn/websockets/socketio additions were needed.
- **Data files:** `datas=[]` — same as the Qt build (no packaged sample data).
- **App-side requirements:** `ui.run(reload=False, show=False, native=False)`
  and a fixed port — exactly the known traps, all handled in the PoC.
  `reload=True` forks a file-watcher process (breaks frozen); `show=True`
  would call `webbrowser.open` (fine, stdlib — untested here); `native=True`
  would pull in pywebview (avoided on purpose).
- `drcell2` itself is picked up by pointing `Analysis(pathex=[REPO])` at the
  repo root; the package lands inside the PYZ archive (it is pure Python),
  so it does not appear as loose files in `_internal/`.

Caveats carried over from PR #4 unchanged: one build per OS; one-file
self-extraction needs an executable temp dir (sandbox `/tmp` is noexec);
unsigned one-file exes remain the classic Windows-antivirus false-positive
candidate.

---

## 4. Architecture for local-vs-HPC compute (design, not implemented)

The GUI-independent `drcell2/analysis/` package (round-2.1 design) is the
enabler: both backends call the same functions; results are the same
`FeatureResult`-shaped objects either way, so views don't care where a
computation ran.

### 4.1 The abstraction

```
drcell2/compute/
    __init__.py      # get_backend(name), registry
    base.py          # ComputeBackend protocol + JobSpec / JobHandle
    local.py         # LocalBackend
    ssh.py           # SSHBackend
    jobs.py          # (shared) drcell2.jobs.run — the HPC-side entry point
```

```python
@dataclass
class JobSpec:
    entry: str                  # "drcell2.jobs.run"
    recording: RecordingRef     # path, size, mtime, sha256 (or head/tail hash)
    time_range: tuple | None    # partial-load window (avoids staging 747 MB)
    params: dict                # action id + parameters (JSON-serialisable)
    cpus: int = 1
    env: str = "drcell2"        # conda env name on the HPC

class JobHandle:
    id: str
    state: Literal["queued", "staging", "submitted", "running",
                   "retrieving", "done", "failed", "cancelled"]
    status: str                 # last human-readable line
    progress: float | None      # 0..1
    async def wait(timeout=None) -> JobResult
    def cancel() -> None
    async def stream() -> AsyncIterator[str]   # log/status lines
```

**LocalBackend** (1–2 days): short actions (<a few s — bursts, matrices)
run in the NiceGUI thread pool via `run.io_bound`, exactly as the PoC does.
Long pipeline stages run as a *subprocess* (`python -m drcell2.jobs.run
spec.json`) so they are cancellable (`kill` the process group) and cannot
wedge the event loop; the job writes progress as JSON lines on stdout, read
with an async pipe — this is also the *same* protocol the SSH backend uses,
so the UI code is backend-agnostic from day one.

### 4.2 SSHBackend (4–7 days, the concrete design)

**What runs where:** the browser + NiceGUI server stay on Manuel's
workstation. The HPC needs only Python ≥3.10 with the four analysis deps —
**no NiceGUI on the cluster**. Preferred: a `drcell2` conda env created once
from a committed `environment.yml` (`mamba env create -f …`). Fallback (not
recommended): ship the PyInstaller worker bundle (~316 MB, once) — fragile
across clusters' glibc versions.

**Upload vs read in place — three tiers, probed in order:**

1. **Shared filesystem** (if Manuel's data dirs are NFS/Lustre-mounted on
   the cluster — *Question 2*): nothing is ever copied. The backend config
   carries a `path_map: ["/local/prefix", "/hpc/prefix"]`; it verifies with
   `ssh host stat -c '%s %Y' path` that the file is visible with the right
   size+mtime. This is the ideal case and makes the SSH backend nearly
   trivial.
2. **Stage-once cache keyed by content identity** (no shared FS): key =
   `(size, mtime, hash of first+last 1 MiB)` (a full sha256 of 747 MB costs
   ~2–4 s — acceptable but unnecessary). Upload with `rsync -a --partial`
   (resumable) or `sftp.put` to `$WORK/drcell2-cache/<key>/` — **fast scratch,
   not home** (home dirs are quota-limited and slow on most clusters).
   Subsequent jobs reference the cache path; the GUI shows "cached ✓".
3. **Stage only the window you need**: `read_drcell_mat(time_range=…)` is
   already implemented — for interactive detection experiments on the 747 MB
   Japan RAW, extract the 30–60 s slice workstation-side (~50–70 MB
   compressed) and stage that. Most interactive HPC jobs never need the full
   file.

**Results** come back small: spike trains + bursts as `.npz` (a few MB),
60×60 matrices as 29 KB — retrieved into the local result store; views
update identically to local results.

**Authentication:** key-based SSH only — paramiko with
`look_for_keys=True, allow_agent=True` (or plain `ssh` subprocess with
`BatchMode=yes`). The GUI must never prompt for passwords; on auth failure
it shows an actionable error ("run `ssh-copyid user@hpc` once"). Host-key
verification: TOFU with a one-time fingerprint dialog, stored in the
settings dir. If the cluster requires 2FA/MFA on every login, the whole
design degrades — that would be *Question 3.5* for the cluster admins.

**Job states:** `queued → staging → submitted → running → retrieving →
done | failed | cancelled`, mapped from SLURM via `squeue -j <id> -o %T`
polled every **5–10 s** (do not hammer the scheduler). Plain-SSH mode (no
scheduler): `nohup … & echo $!` + a `state.json` the job writes; poll
process liveness + tail `events.jsonl`. **Cancellation:** `scancel <id>`
(SLURM) or `kill <pid>` (plain), plus a cooperative flag file for cleanup.

**What honestly cannot work interactively:** live plotting of remote
intermediates (watching a raster build up while detection runs on the HPC).
The MVP streams *status lines and progress fractions* only — the same
stage-log pattern the PoC proves — and returns final results as artifacts.
Live raw-signal scrolling from a remote file is out entirely.

**Minimum viable version:** config dialog (host/user/key/scheduler/env/path
map) + a "Run on HPC" button on the pipeline actions + streamed status +
result retrieval + cancel. That is the 4–7 day estimate; testing against the
real cluster can only be done by Manuel.

---

## 5. Cost of the switch: mapping the Qt GUI onto NiceGUI

Current inventory (master, 2026-12-16): 7 tabs (Data, Preprocessing, Spike
Detection, Spike Sorting, Feature calculation, Export, Tools), **31
registered actions**, **8 detection variants**, **7 plot styles** (raw-all,
raw-rows, raster, pairwise-synchrony, spike-contrast, graph, feature-map),
4 themes, JSON settings store. ~3,550 GUI lines:
`views.py` 905, `actions.py` 746, `app.py` 696, `detection.py` 507,
`theme.py` 469, `plotstyles.py` 164, `settings.py` 67.

| Qt piece | NiceGUI equivalent | Port cost |
|---|---|---|
| `QTabWidget` + 7 tabs | `ui.tabs` / `ui.card` | 1:1, trivial |
| **ActionSpec registry** (31 actions) | registry itself is toolkit-free metadata — reusable **as-is**; button generation + parameter dialogs → `ui.button` + `ui.dialog` | rewrite ~½ of actions.py wiring |
| **DetectionVariant registry** (8) | same — registry reusable; selector + parameter slots → `ui.select` + inputs | small |
| **PlotStyle registry** (7) | registry reusable; one page-level selector + overlay checkboxes | small |
| raw-all / raw-rows views (matplotlib) | `ui.pyplot` (server PNG) or ECharts line + decimation; row paging → pagination control | medium |
| raster view | ECharts scatter + dataZoom — **better than Qt** (zoom/pan for free); adaptive decimation logic ports | medium |
| pairwise-synchrony (matrix) | ECharts heatmap — **better** (hover values, zoom) | small |
| spike-contrast (2 panels) | ECharts lines | small |
| graph / TSPE + network measures | ECharts/Plotly graph (interactive node dragging) — better than static Qt axes | medium |
| feature-map | ECharts scatter on the electrode grid | small |
| per-variant overlay checkboxes | ECharts series/legend toggles | 1:1 |
| 4 themes (WCAG-tested) | Quasar dark/light + CSS variables; theme.py rewritten (~469 → ~150 lines CSS); WCAG test rewritten | medium |
| settings JSON store | unchanged | none |
| `QFileDialog` (open recording) | **lost** — browser upload (`ui.upload` → server temp; fine for a local server) or a server-side file browser (custom, ~1 day) | the one real UX regression |
| `--offscreen` smoke tests (17) | `nicegui.testing` user simulation (proven in the PoC) — **better** for CI: no Qt platform plugin, no libGL | rewrite |
| PyInstaller (PR #4) | same story, verified (§3); startup actually *faster* than Qt here | spec ≈ identical |

**What gets easier:** no per-OS Qt platform plugin problems (the smoke
suite's main fragility), HTML-native interactivity for matrices/graphs,
CSS theming, headless CI testing, and remote access is free (point any
browser at the workstation). **What gets harder:** the browser as rendering
engine (no pixel-perfect control), file dialogs, dependency drift of a
fast-moving framework (§2.3 list), page-scoped state discipline, and a
marginally larger interaction payload (182 KB/page here — irrelevant).

**Effort estimates** (focused work, one developer, reusing `analysis/` +
registries, PoC learnings included):

| Option | Scope | Estimate |
|---|---|---|
| (a) stay PySide6 | nothing new; optionally the `ComputeBackend` from §4 | 0 (+1–2 d LocalBackend, +4–7 d SSHBackend) |
| (b) full NiceGUI local app | all 7 views + 31 dialog wirings + theme + settings + packaging + docs + re-test | **3–4 weeks** |
| (c) hybrid: Qt app stays, NiceGUI mode with a subset (raster, synchrony, spike-contrast, feature-map + the feature-calculation buttons) | one more front end over the same `analysis/` | **1.5–2.5 weeks** + permanent two-front-end maintenance |
| (d) do nothing yet | — | 0 |

### Recommendation

**My pick: (a) — stay with PySide6 for the desktop GUI now, and build the
`ComputeBackend` (§4) as its own item; keep the NiceGUI PoC in the repo as
the proven escape hatch.** Reasons:

1. The stated need — *distribute as a local app* — is already solved by the
   PyInstaller route (PR #4, verified) at the same artifact weight and with
   a *faster* startup than the NiceGUI build here. Switching UIs buys no new
   capability for a single local user.
2. The HPC offload does not need NiceGUI — it needs the backend abstraction,
   which is equally useful behind the Qt GUI (a job panel is a few widgets).
3. The Qt GUI is young, working and covered by 46 headless tests; replacing
   it means re-testing everything for parity in a new toolkit, and the PoC
   showed even a 380-line page collects API-drift scars in NiceGUI 3.x.
4. *But* the PoC also proves the switch is cheap *later*: if the browser UI
   becomes a real want (Q1), do the full port **(b)** while the GUI is still
   small — 3–4 weeks, no dead end in sight. I would avoid **(c)** unless the
   Qt app must stay for a specific reason (e.g. spike-sorting interactivity
   that needs native widgets): two front ends over the same backend is a
   permanent tax.

**What the decision hinges on:** Q1 (browser as primary UI → port now),
Q2 (shared filesystem → SSH backend size), and how much re-testing Manuel
accepts for the young Qt GUI.

---

## 6. Reproducing everything

See [`prototypes/nicegui-poc/README.md`](../prototypes/nicegui-poc/README.md)
— venv setup (NiceGUI is deliberately **not** added to
`drcell2/requirements.txt`: it is a prototype-only dependency and would drag
fastapi/uvicorn into every Qt-app install; flag if you want it pinned
somewhere, e.g. `prototypes/requirements.txt`), serving, headless test,
socket.io test, and both PyInstaller builds.

All numbers in §2–3 come from those scripts run on 2026-12-16; the frozen
artifacts measured were built from this branch's prototype.
