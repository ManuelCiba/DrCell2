# STTW / SWTTEO check — DrCell1 implementation vs Lieb, Stark & Thielemann (2017)

**Paper:** Lieb F, Stark H-G, Thielemann C (2017). A stationary wavelet
transform and a time-frequency based spike detection algorithm for
extracellular recorded data. *J. Neural Eng.* 14:036013.
doi:10.1088/1741-2552/aa654b. (Vault: `Lieb_2017_wavelet-spike-detection`.)

**Implementation audited (DrCell1, this repo):**
`shared/Spikedetection/Spikedetection_SWTEO/` — `testfoo.m` (the version
actually used), `combinedSpikeDetection.m` (the only entry point reachable
from the GUI, `Neuro/Neuro.m:5054` and
`shared/Tool_AutomatedAnalysis/GUI_AutomatedAnalysis.m:663,684`),
`spikedetection_swtteo.m` / `old_spikedetection_swtteo.m` (unused older
variants), `schwellwert.m`, `getSpikePositions.m`, `myTEOcircshift.m`.

The paper calls the algorithm **SWTTEO**; the vault note and Manuel's
request call it **STTW** — same algorithm.

---

## 1. What matches the paper

| Paper (citation) | DrCell1 (`testfoo.m`, the version in use) | Verdict |
|---|---|---|
| SWT instead of DWT: filter coefficients dyadically up-sampled, no downsampling (§3.2, p. 5; fig. 5(b)) | `lo_D = dyadup(lo_D,0,1)` + `conv2(ss,lo_D','valid')` per level (lines 100-131) | ✅ |
| TEO per SWT low-pass sub-band: Ψ(x(n)) = x²(n) − x(n−1)x(n+1) (eq. (5), p. 4) | `TEO = @(x,k) (x.^2 − myTEOcircshift(x,[-k,0]).*myTEOcircshift(x,[k,0]))`, k=1 (line 54) | ✅ |
| Each sub-band smoothed independently, then summed; threshold at the **combined** output, not per sub-band (§3.2, p. 5) | per level: `temp2 = conv2(temp, wind,'same')` (Hamming), `out_ = out_ + temp2`; threshold on `out_` (lines 111-132, 137+) | ✅ |
| Smoothing = Hamming window "of specific length, usually in the range of a spike duration" (§3.2, p. 5) | `wind = hamming(params.winlength)` (line 112) | ✅ |
| Final parameters: **sym5**, **decomposition level 2**, **1.3 ms smoothing window** (§6.2, p. 9-10: "For subsequent usages the sym5 wavelet has been chosen together with a smoothing window length of 1.3 ms and a decomposition level of 2") | defaults `wavelet='sym5'`, `wavLevel=2`, `winlength=ceil(1.3e-3*fs)` (lines 238-245) | ✅ |
| Window normalisation does not help (§6.2 / table 4 discussion, p. 9-10) | `normalize_smoothingwindow = 0` default (line 247) | ✅ |
| Evaluation done without prior filtering (§6, p. 8) | `params.filter = 0` default (line 253); prefilter code present but disabled | ✅ |
| Level choice depends on sampling rate (level 2 best at 10 kHz; §6.2, p. 9) | `wavLevel` is a parameter (default 2) | ✅ |

Note the repo's code (dated Feb 2016) *pre-dates* the paper (2017); the
`testfoo.m` defaults nevertheless equal the paper's final published
parameters — consistent with F. Lieb being the author of both.

## 2. Discrepancies / things that need care

1. **The GUI never runs the paper's SWTTEO alone.** The only reachable path
   is `combinedSpikeDetection.m`: it (a) thresholds |raw| with DrCell's own
   λ (ABS-style, no wavelet), (b) uses the resulting spike *count* as
   `numspikes` for SWTTEO (`params.method='numspikes'`), (c) returns the
   **intersection** of the two spike-position sets (lines 33-75). Neither
   count-matching nor intersection appears in Lieb et al. 2017 — the paper
   uses count-matching only to *score* detectors offline (§5.3, p. 8), and
   never proposes it as a detection rule. The GUI checkbox is honest about
   this ("use a combination of the normal spikedetection and those of
   F. Lieb", `Neuro.m:415`), but a DrCell2 user asking for "STTW" must know
   they get the ensemble, not the published detector.
2. **No published threshold rule.** The paper's 'auto' threshold is not
   fixed: for ROC the threshold is swept, for DR it is set so that detected
   = inserted spikes (§5.3, p. 8), and the Discussion (p. 11) explicitly
   leaves the real-data threshold open ("an appropriate threshold needs to
   be estimated… can be based on the amount of noise present in the original
   signal x, but can also depend on the noise present in the decision
   variable y"). The code's `auto` mode uses λ = `global_fac` ×
   `wnoisest(wavedec(s,5,'sym5') level-1 details)` with hand-tuned magic
   constants that **differ between files**: `global_fac = 100` with 'sym4'
   (`spikedetection_swtteo.m:108`) vs `1.11e+03` with 'sym5' (`testfoo.m:139`,
   commented-out alternatives 1.6285e+03/540/1800/430/1198 show manual
   tuning). `testfoo.m`'s unused `auto2` branch (noise estimated on the
   decision variable `out_`, line 154-170) actually implements the second
   suggestion from the paper's Discussion — but is dead code in DrCell1.
   → For DrCell2: expose the threshold rule as a parameter, document that
   the constant is lab-tuned, and validate against F. Lieb's reference
   toolbox (https://github.com/flieb/SpikeDetection-Toolbox, GPL v3).
3. **Wavelet mismatch in the unused variant.** `spikedetection_swtteo.m`
   defaults to **sym4** and has **no smoothing at all** — contradicting the
   paper's own finding that smoothing gives "a large boost in the accuracy"
   (table 4, p. 10: mDR 77.891 without vs 82.173 with 1.3 ms window) and its
   final sym5 choice (table 3, p. 9: sym4 81.456 vs sym5 82.173). Harmless
   today (GUI path uses `testfoo.m`), but `spikedetection_swtteo.m` +
   `old_spikedetection_swtteo.m` + `getSpikePositions_FasterVersionByShKh_BugFixNeeded.m`
   should be quarantined/deleted in DrCell2 to avoid porting the wrong one.
4. **`abs(TEO(·))`.** Both implementations apply an absolute value to the
   TEO before smoothing/summing. The paper never mentions |·| on TEO (block
   diagram fig. 5(b): TEO → smoothing → ⊕). Almost certainly harmless
   (TEO of noise oscillates around zero; |·| turns it into an energy
   envelope), but it is an unspecified deviation — check against the
   reference toolbox when porting.
5. **Spike localisation heuristic is not paper-specified.**
   `getSpikePositions.m` uses a fixed spike duration of 1 ms
   (`spikeduration = 1e-3*fs`) plus an `offset = 3` samples search window,
   and takes the max-|amplitude| sample of the raw signal inside the
   interval. The paper only defines a ±0.2 ms match tolerance for
   *evaluation* (§5.3, p. 8); it specifies no localisation rule (and notes
   UL-dataset spike durations of 1-3 ms, §5.2, p. 7 — a 1 ms fixed duration
   would under-separate there). Fine as a heuristic; document it.
6. **Boundary handling is ad hoc.** `extendswt` periodically extends the
   signal (standard SWT practice, not specified in the paper); but
   `myTEOcircshift` additionally replaces circshift's wrapped values with
   flipped copies at the boundary (`testfoo.m` only) — an ad hoc rule with
   no counterpart in the paper.
7. **`swa = swa(2:end,:)`** drops the first convolution sample to align even-length
   filters (`testfoo.m:106`) — an implementation detail the paper does not
   discuss; keep it when porting to preserve behaviour.
8. **HD-MEA batching** (`combinedSpikeDetection.m:56-67`, channels processed
   in blocks of 440 for memory) is DrCell engineering, not algorithm
   content — irrelevant to fidelity, relevant when porting.
9. **Sample-offset fix:** `TS = tmp-1` ("time stamps had one sample offset",
   `combinedSpikeDetection.m:85`) and `tmp(tmp<=0)=1` — DrCell-side fixes;
   keep, they concern the DrCell TS format, not the paper.

## 3. Consequences for the DrCell2 port

* Port **`testfoo.m`** (sym5/level-2/1.3 ms Hamming, no normalisation, no
  prefilter) as the reference SWTTEO — it is the paper-faithful variant.
  `pywt.swt` (PyWavelets) with `trim_approx=False`, or a manual à-trous
  implementation matching `dyadup` semantics, reproduces the SWT.
* Decide explicitly whether DrCell2 keeps the **combined**
  (threshold ∩ STTW) mode as a *separately named* option (it is a useful
  precision booster but it is not "STTW"); never expose the ensemble as
  "Lieb 2017".
* Make the threshold rule a first-class parameter (factor × noise-estimate,
  with the option to estimate noise on the decision variable = paper
  Discussion p. 11), and record the tuned constant's provenance.
* Validate the Python port against (a) the MATLAB output on a golden file,
  (b) F. Lieb's GPL v3 reference toolbox where behaviour is ambiguous
  (|TEO|, boundary rules).
* Delete/quarantine `spikedetection_swtteo.m`, `old_spikedetection_swtteo.m`,
  `getSpikePositions_FasterVersionByShKh_BugFixNeeded.m` in DrCell2 so the
  wrong-parameter variant cannot be ported by mistake.
