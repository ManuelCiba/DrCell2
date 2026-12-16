# Numerical validation plan — MATLAB DrCell1 vs the Python port

**Status: round 2.1 implemented the first ported stages** (§0 below:
DrCell `.mat` I/O, 50 Hz preprocessing filter, threshold spike
detection, ISI-threshold / Selinger / Kapucu burst detection,
event-overlap network bursts, Selinger CC + STTC + PySpike synchrony
matrices, native Spike-Contrast).  They carry per-function fidelity
notes and synthetic + real-data tests, but **no golden-file comparison
against MATLAB yet** — the golden plan in §1-§5 below still applies
unchanged and is the required next step before any of these numbers
are used for science.  This document defines the golden-file
validation that every ported numerics stage of DrCell2 must pass
before its results may be shown in the GUI or consumed by downstream
stages. It complements [`docs/sttw-check.md`](sttw-check.md)
(algorithm fidelity of the STTW port) and the portability audit
(2026-12-11, vault `Reports/DrCell2/`).

DrCell1 (MATLAB) stays in this repository as the behavioural reference.
The sandbox has no MATLAB, so **golden reference outputs are produced on
Manuel's machine** and committed (or hash-registered) here; CI then runs
the Python port against them without needing MATLAB.

---

## 0. Round 2.1 — what is ported, and how far it is verified

All ports live in `drcell2/analysis/` (GUI-independent), tested in
`drcell2/tests/test_analysis.py` (29 tests, synthetic hand-computed
expectations + real test recordings) and `test_smoke.py` (17 GUI-level
tests, real-data path through the GUI).  Verified 2026-12-16 on 1 CPU:
analysis suite **29/29 in ~8 s** (no GUI dependency; also 29/29 under
NumPy 2.2), full headless suite incl. the GUI tests **46/46 in ~82 s**
(PySide6, `QT_QPA_PLATFORM=offscreen`).

### 0.1 I/O — `analysis/drcell1_io.py` (port of `read_mat.m`, reading side)

* Supports MATLAB **v7** (scipy) and **v7.3/HDF5** (h5py; the Japan and
  Lille test files are v7.3), the historical `temp` wrapper
  (`read_mat.m:46-48`), RAW files (`M/T/SaRa/rec_dur/EL_NUMS/…`) and
  TS files (`SPIKEZ.TS/AMP/N/PREF`, incl. the `TS == 0` →
  `SPIKEZ.neg` fallback of `read_mat.m:89-94`).
* RAW loads accept a **time window + channel subset** (the Japan RAW is
  64ch × 600 s × float64 ≈ 780 MB — h5py partial reads make a 30 s
  window a 1.5 s operation).  `M` is cast to **float32** exactly like
  `read_mat.m:64` (`RAW.M = single(temp.M)`).
* Per-channel spike times from TS matrices: non-zero entries, **sorted**
  (`read_mat.m` does not sort, but every consumer needs ascending
  trains and `mea-drug-effect-workflow` sorts explicitly).
* TS "raw signal" reconstruction is **lazy**: `read_mat.m:183-196`
  materialises the amplitude-stem matrix eagerly; DrCell2 rebuilds it
  on first access (a 60-electrode × 180 s TS file would otherwise cost
  >400 MB on load).  Indexing verified: `ceil(TS*SaRa)+1` (1-based) ⇔
  `ceil(t*fs)` (0-based) — asserted by test.  v7.3 TS files decode
  `PREF/EL_NAMES` (references into `#refs#`) like the RAW path — this
  was silently missing (the GUI fell back to `EL <num>` labels, and
  with MATLAB-double `EL_NUMS` rendered them as "EL 57.0"); found and
  fixed on the real Lille file, pinned by
  `test_v73_ts_reads_pref_el_names`.
* Electrode layouts: MCS 60-grid numbering (`EL 12…87` → 8×8 minus
  corners) vs sequential (Japan 1…64) vs near-square (16ch wells).
* Verified: v7 round-trip on a synthetic TS written with scipy (spikes,
  amplitudes, metadata, reconstruction indexing, layout); real loads of
  the Labview (v7), Lille (v7.3) and Japan (v7.3, partial) files.
  **Unverified:** byte-level v7.3 string/metadata fidelity (only the
  numeric paths matter downstream); behaviour on Axion/MCS/3brain
  vendor files (not ported yet).

### 0.2 Preprocessing filter — `analysis/filtering.py` (port of `bandstop.m`)

* DrCell1's default with `lowerBoundary == 0` is a **50 Hz high-pass**
  Chebyshev-II (order 3, 20 dB stopband, `HP_cheby2_order3_ripple20`),
  applied **causally** — reproduced with `scipy.signal.cheby2(...,
  output="sos")` + `sosfilt`.  `filtfilt` (zero-phase) would NOT match
  and is never used.
* Verified: DC attenuation ≤ 0.15 (stopband), unity passband gain at
  1 kHz, determinism, dtype preservation.  **Unverified:** bit-parity
  of the filter coefficients vs MATLAB's `cheby2`/`zp2sos` (same
  bilinear design expected — Tier-B hazard: MATLAB filters in
  `single`, the port computes in float64 and casts back).

### 0.3 Spike detection — `analysis/spikedetection.py` (ports of
`calculateThreshold.m` + `spikedetection.m`)

* Auto (non-simple) threshold path: 50 ms noise windows with
  `std < 5`, half-window advance on rejection, 2 s worth collected
  per electrode, `threshold = -Multiplier × COL_RMS`; the "noisy"
  sentinel 10000 (`calculateThreshold.m:171`) suppresses detection.
* Detection: contiguous below-threshold runs, spike time = time of the
  run **minimum**, amplitude = that value (`spikedetection.m:198`).
* Verified on synthetic signals: threshold = −5×RMS exactly; wavelet
  minima recovered within 3 ms; sentinel electrodes yield no spikes.
  Real run (Japan 60-90 s, filtered): 2983 spikes on 61/64 electrodes.
* **Documented deviations / hazards:**
  - window starts are 1-based in MATLAB (`int32(0.01*SaRa+1)`) — the
    0-based port can shift the noise-window grid by ±1 sample
    (Tier-B: affects COL_RMS only through window contents);
  - `spikedetection.m:136-138` zeros the mask of channel 1 for
    recordings with > 60 electrodes (`M2(:,1) = 0`) — almost certainly
    a MATLAB indexing bug (it kills one *column*, not one *row*).
    DrCell2 does **not** replicate it (the Japan 64ch file would lose
    electrode 1);
  - dynamic thresholds (`DynamicThreshold.m`) not ported.
* **Unverified:** golden-file parity (planned as stage S1).

### 0.4 Burst detection — `analysis/bursts.py`

* `bursts_isi_max` — faithful port of `Burstdetection_ISImax`
  (`burstdetection.m:828-874`): greedy segmentation from spike *m*
  while `ISI <= ISI_max`; `o >= SIB_min` → burst; `m += o`; then the
  `IBI_min` idle skip.  0-padded trains drop `t <= 0` entries like
  MATLAB's `nonzeros()`.  Scalar or per-channel `ISI_max` (as produced
  by Selinger/Kapucu) is supported like `burstdetection.m:834-839`.
* `bursts_chiappalone` — the **documented intent** of DrCell1's
  `'chiappalone'` case, NOT a replication of its parameter defect:
  `burstdetection.m:92-93` calls
  `Burstdetection_ISImax(SPIKES,100,10,0)`, but the function contract
  is `ISI_max /s` (`burstdetection.m:828`) and every other call site
  passes seconds (the `'baker'` case uses the `pref.ISI_max` GUI
  default `0.1`).  The literal `100` is a **unit slip** — 100 s where
  100 ms was intended — and with `ISI_max = 100` s every ISI of a
  minutes-long recording satisfies `ISI <= ISI_max`, merging all
  spikes into a single meaningless burst per electrode.  The port
  applies the intent (`isi_max_s = 0.1`, `SIB_min = 10`,
  `IBI_min = 0`, pinned by `test_chiappalone_port_uses_documented_intent`).
  Reproducing the *defect* for bit-fidelity is still possible
  explicitly (`bursts_isi_max(spikes, 100.0, 10, 0.0)`) but is not
  planned: stage B1 below lists isi_max/kapucu/selinger/…, not the
  `'chiappalone'` literal (open question for Manuel, see the
  portation-review follow-up report).
* `bursts_selinger` — port of `Burstdetection_SELINGER`
  (`burstdetection.m:220-377`): log10-ISI histogram (pooled over all
  electrodes for the `'selinger'` case, per-electrode for
  `'selinger_one_el'`), `ceil(sqrt(n))` bins, bins ≤ 1 ms zeroed, Otsu
  threshold (`mean(find(sigma_b² == max))`, round-half-away),
  `TH = max(TH, TH_min)` with DrCell1's 100 ms default, then ISImax
  with `SIB_min = 3, IBI_min = 0`.
* `bursts_kapucu` — port of `Burstdetection_KAPUCU`
  (`burstdetection.m:151-218`): per-electrode ISI histogram (100 bins,
  `[0, max ISI]`), CMA = `cumsum/1..bins`, first CMA maximum,
  skewness alphas (skew<1: 1/0.5, <4: 0.7/0.5, <9: 0.5/0.3, else
  0.3/0.1; `scipy.stats.skew(bias=True)` = MATLAB's default
  estimator), threshold = first bin after the maximum where
  `CMA <= CMA_max × alpha1`.
* `detect_bursts_workflow` — mea-drug-effect-workflow semantics
  (split at `ISI > threshold`, keep segments ≥ min spikes, per-
  electrode min burst rate filter; production defaults 100 ms / 0.05 Hz
  and 1000 ms / 0.005 Hz).
* `detect_network_bursts_event_overlap` — mea-wf sweep line (≥ 3
  simultaneously bursting electrodes, ≥ 0.1 s; `+1` before `−1` at
  equal times).
* **Strongest cross-check available without MATLAB:** `bursts_isi_max`
  (DrCell1 loop) ≡ `detect_bursts_workflow` (production semantics) for
  `IBI_min = 0` and no burst-rate filter — asserted on 20 random
  trains and on the real Labview recording (853 = 853 bursts).
* **Documented deviations:**
  - Kapucu: when the CMA maximum falls into the **last** histogram bin
    (near-uniform ISI trains, all ISIs in one bin), DrCell1 raises a
    MATLAB index error (`CMA_cut` emptied by `burstdetection.m:207` →
    `threshold_alpha1_array(1,1)` out of bounds at `:211`) — it
    *crashes*; the port treats it as "no threshold" (no bursts on that
    electrode) instead, pinned by
    `test_kapucu_last_bin_near_uniform_isis`;
  - the workflow variant does not drop `t = 0` spikes (mea-wf passes
    real spike trains); the DrCell1 ports do (0 = padding in TS
    matrices);
  - `BurstParameterCalculation` is ported as a subset (N, BR, mean
    BD/SIB/IBI per electrode + chip-level means over non-zeros).
* **Unverified:** golden-file parity (planned as stage B1/B2); the
  `BurstParameterCalculation` `CollectiveVariance` chip-level
  std-weights are simplified to plain means over non-zero values.

### 0.5 Synchrony — `analysis/synchrony.py`

* `selinger_cc_matrix` — port of `mea-drug-effect-workflow
  synchrony_measures.py::binned_matrix/selinger_cc_mean` (binary 0.5 s
  bins, last incomplete bin dropped, constant/silent trains → NaN).
* `sttc_matrix` — port of the same module's Cutts & Eglen 2014 STTC
  (dt = 5 ms, over-tiling trains excluded, elephant's 0/0 → term = 1).
* `pyspike_matrix` — thin wrapper over PySpike 0.9 (the library the
  production pipeline uses through elephant): ISI-distance,
  SPIKE-distance, rate-independent SPIKE-distance, SPIKE-sync.
  Note: PySpike imports its compiled `pyspike.cython.*` backends via
  `try/except` and **silently** degrades to a ~100× slower pure-Python
  path when they are missing — see `drcell2/requirements.txt` and
  `docs/getting-started.md` > "Building a standalone app" for why
  `drcell2.spec` pins them as hiddenimports and how to check.
* Verified on synthetic trains (complementary bins → r = −1,
  identical trains → 1, shifted trains → STTC ≈ 1, dense trains → NaN)
  and on the real Labview recording.  **Unverified:** elephant
  cross-check of the adaptive (MRTS='auto') variants the production
  pipeline uses — plain PySpike matrices are computed here.

### 0.6 Spike-Contrast — `analysis/spikecontrast.py`

* Native implementation of the published curve (Ciba et al. 2018):
  `S(Δ) = C(Δ)·A(Δ)`, contrast of half-overlapping binned population
  counts `C = Σ|θ_{k+1} − θ_k| / (2 N_sp)`, amplitude
  `A = (Σ n_k θ_k / Σ θ_k − 1)/(E − 1)`, Δ from half the recording down
  to `max(ISI_min/2, 10 ms)` in factor-0.9 steps — exactly the
  definition in the mea-drug-effect-workflow feature catalogue
  (`lib/feature_catalog/catalog.py`, entry `sc_curve`).
* Verified: bounds [0, 1], synchronous trains score higher than
  asynchronous ones, degenerate inputs safe.  Real data: S_max = 0.86
  at 2.78 s on the filtered Japan slice (a strongly bursty epoch).
* **Unverified — important:** numerical cross-check against
  `elephant.spike_train_synchrony.spike_contrast` (the production
  implementation).  The formula follows the catalogue; the exact
  binning edge convention of elephant (closed/open intervals at bin
  borders) may differ by one spike per border.  Do not use for
  science before this check passes.

### 0.7 Which parameter produced a quoted burst count

Burst counts depend on the *post-filters*, not only on the detector —
every quoted count must name them.  Worked example on the Japan RAW
test slice (60–90 s window, 64 electrodes, **2983 spikes on 61/64**,
review-verified), ISI threshold 100 ms:

| Parameterisation | Bursts |
|---|---|
| `bursts_isi_max(spikes, 0.1, 3, IBI_min=0)` — no post-filter | **249** |
| `bursts_isi_max(spikes, 0.1, 3, IBI_min=0.05)` — DrCell1 idle skip | **249** (no change here) |
| `detect_bursts_workflow(spikes, 0.1, 3, min_burst_rate=0.0)` — no post-filter | **249** |
| **`detect_bursts_workflow(spikes, 0.1, 3, min_burst_rate=0.05)` — the registered `bursts_100ms` GUI preset** | **236** |
| ISI 1000 ms, no filter / `bursts_1000ms` preset (`min_burst_rate=0.005`) | **143** / **143** |

So: **236 is the workflow-preset count** — `min_burst_rate_hz = 0.05`
drops the 13 electrodes that burst exactly once in 30 s (1/30 Hz <
0.05 Hz).  The 1000 ms count is unaffected because 0.005 Hz × 30 s =
0.15 is below every electrode's rate.  The post-merge review guessed
the 236 came from `IBI_min = 0.05` — **refuted**: `IBI_min` is not a
parameter of the workflow path at all (only of the DrCell1
`bursts_isi_max` port), and even there it loses zero bursts on this
recording (second row).  Pinned by
`test_japan_burst_counts_parameter_attribution`.



## 1. What gets compared, stage by stage

| # | Stage | DrCell1 reference | Compared quantity |
|---|-------|-------------------|-------------------|
| P1 | Preprocessing — 50 Hz band-stop (Chebyshev II, SOS, **causal** filter) and bad-electrode ops | `shared/Filter/bandstop.m`, `Neuro/Neuro.m` preprocess path | filtered RAW matrix (all channels, full length), per channel |
| S1 | Spike detection, DrCell threshold (Nick et al. 2013) | `shared/Spikedetection/spikedetection.m`, `calculateThreshold.m` | per-channel spike **sample indices**, per-spike amplitudes, per-channel threshold value |
| S2 | Spike detection, bare STTW/SWTTEO (paper parameters) | `shared/Spikedetection/Spikedetection_SWTEO/testfoo.m` | per-channel spike sample indices **plus intermediates**: SWT detail coefficients, TEO decision variable, threshold value |
| S3 | Combined (threshold ∩ STTW, lab-tuned) ensemble | `combinedSpikeDetection.m` (the DrCell1 GUI default) | intersection spike sample indices |
| B1 | Burst detection, every algorithm of the switch | `Neuro/Burstdetection/burstdetection.m` (baker100/baker200/isi_max/kapucu/selinger/cocatre/jungblut/wagenaar/tam) | burst start/end **sample indices** per channel |
| B2 | Network bursts | `Neuro/Networkburstdetection/networkburstdetection*.m` (chiappalone/pasquale/jimbo/mc variants) | NB start/end indices + participating-channel sets |
| F1 | Feature calculations | `CalcFeatures_function.m` (Automated-Analysis feature set) + `Spike-Contrast`, `SyncMeasure_*`, `TSPE.m` | full feature table per electrode/window; synchrony scalars; TSPE connectivity matrices + graph measures |

Each stage is validated **independently**: a stage's Python output may
only be consumed downstream once its own golden test passes.

## 2. How golden references are produced and stored

- Manuel runs DrCell1 (MATLAB) on the chosen recordings (§3) with pinned
  parameters; small MATLAB dump scripts (one per stage, to be added next
  to each port — e.g. `tests/golden/matlab/dump_S1_threshold.m`) write
  the exact arrays being compared to `_RAW.mat`, `_TS.mat` and per-stage
  `.mat` files, plus the feature table as csv.
- Every golden set records: DrCell1 commit hash, MATLAB version and
  toolbox versions, all parameter values, and a `manifest.json` with the
  SHA-256 of every file.
- Files live under `tests/golden/` if size and data-owner consent allow
  (keep them a few MB); otherwise only the manifest + regeneration
  script is committed and the data stays on Manuel's machine.
- Golden data is never edited by hand — regeneration is the only path.

## 3. Recordings used

| ID | Recording | Why |
|----|-----------|-----|
| R1 | ~60 s slice of a typical cortical-culture recording (60 electrodes, 10 kHz), moderate firing | the common path (P1→F1) |
| R2 | Bursty recording with clear bursts + network bursts | exercises B1/B2 and burst features |
| R3 | Near-silent recording (and single silent channels inside R1) | edge cases: empty trains, threshold sentinel 10000→NaN, idle electrodes |
| R4 | Synthetic edge cases, generated by a committed seeded script | one spike/channel; two spikes 1 ms apart (refractory boundary); pure 50 Hz line-noise channel (filter check); saturated/flat channel; samples exactly at threshold |
| R5 | (later, when the reader lands) one Axion `.spk` recording | validates the reader path against DrCell1's `axion_spk2TS.m` output |

R1–R3 come from Manuel's data (use `data/sample/` content where it
matches); R4 is fully synthetic and reproducible.

## 4. Tolerance and tie-breaking rules

**Tier A — exact match (integers/indices):** spike sample indices, burst
and network-burst boundary indices, per-channel spike counts, electrode
labels and order. An off-by-one is a **failure**, never a tolerance.
Known systematic traps to encode as tests:

- MATLAB 1-based vs Python 0-based indices — compare in one convention,
  documented per test;
- DrCell's `TS = tmp-1` sample-offset fix and `tmp(tmp<=0)=1` clamping
  (`combinedSpikeDetection.m:85`) must be replicated;
- stable sort on both sides: MATLAB `sort` is stable → use
  `np.argsort(kind="stable")`;
- peak localisation inside a window: first maximum wins on both sides
  (MATLAB `max` and `np.argmax` both return the first occurrence —
  asserted, not assumed).

**Tier B — tight float match:** continuous intermediates and scalar
features (filtered signal, TEO decision variable, thresholds, spike
amplitudes, firing rates, burst durations, feature-table values,
synchrony scalars): `rtol = 1e-9`, `atol = 1e-12` in the quantity's
unit. NaN/Inf must match positionally (including the 10000→NaN threshold
sentinel).

**Tier C — RNG/iterative methods** (k-means sorting, surrogate-thresholded
TSPE): bit-parity is not achievable across MATLAB/Python RNGs. Where a
seed exists, pin it on both sides and compare with `rtol = 1e-6`; where
it does not (k-means), compare *quality metrics and cluster-count
agreement*, not labels, and document that in the test.

**Near-threshold tie-breaking:** both implementations compare with
strict `>` on the identical decision variable — **no epsilon** on the
comparison itself. A sample that flips across the threshold between
MATLAB and Python signals a Tier-B violation upstream (filter/TEO
mismatch); the fix is correcting the numerics, never widening the
tolerance. Where the last bits genuinely differ due to summation order,
the Python reduction is rewritten to match MATLAB's operation order
instead of accepting the drift.

**Known parity hazards to encode** (from the portability audit):
`std` with `ddof=1` (not numpy's default `ddof=0`); causal `sosfilt`
(never zero-phase `sosfiltfilt`); `medfilt1` → `scipy.signal.medfilt`;
`interp1` → `np.interp`; int32 window arithmetic; `filtfilt` pad-length
edge differences; per-electrode vs pooled ISI in burst detection.

## 5. Process

1. Every ported stage lands **together with its golden test** in the
   same PR; the test fails until parity is reached (no skips in CI).
2. CI (no MATLAB) runs the Python port against the committed golden
   files; regenerating them is a documented one-command run on Manuel's
   machine.
3. Failure reports state, per stage: fraction of exactly-matching spike
   indices, max |Δ| / rtol violations per quantity, and the (bounded)
   list of mismatching sample indices.
4. The bare STTW port is additionally checked against F. Lieb's GPL v3
   reference toolbox for the paper-unspecified choices (|TEO|, boundary
   handling) — see `docs/sttw-check.md` §2.

## 6. Non-goals

- The cardio branch (out of scope for now).
- Interactive manual spike sorting (GUI behaviour, no numeric parity).
- Performance parity.
