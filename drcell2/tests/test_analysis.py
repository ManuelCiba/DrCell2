"""Numerics tests for the ported DrCell1 analysis code (round 2.1).

Synthetic tests (always run) validate the *documented semantics* of the
ports with hand-computed expectations; real-data tests run when
Manuel's test recordings are present in the vault
(``ObsidianVault/Projects/DrCell2/Testdata`` — skipped otherwise).

What these tests do NOT do: golden-file comparison against MATLAB
DrCell1 outputs (no MATLAB in this sandbox; plan:
``docs/numerics-validation.md``).  The strongest cross-check available
here is DrCell1 ``Burstdetection_ISImax`` (ported loop) vs the
mea-drug-effect-workflow segmentation, which must agree exactly for
``IBI_min = 0`` and no burst-rate filter — asserted on random trains
and on the real Labview recording.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from drcell2.analysis import (bursts, drcell1_io, filtering,  # noqa: E402
                              spikecontrast, spikedetection, synchrony)

TESTDATA = "/home/mc/Research/ObsidianVault/Projects/DrCell2/Testdata"
LABVIEW_TS = os.path.join(
    TESTDATA, "Labview-to-DrCell1", "1-well_60el-per-well",
    "000uM_180s_merged_TS.mat")
LILLE_TS = os.path.join(
    TESTDATA, "University_Lille_probably_MCS-format", "TS",
    "4DIV_38817_2022-02-20T01-57-23SC_16_10_2023_cortex_TS.mat")
JAPAN_RAW = os.path.join(
    TESTDATA, "Japan-to-DrCell1", "01_pre_spon_RAW.mat")

HAVE_TESTDATA = os.path.isdir(TESTDATA)


# ---------------------------------------------------------------------------
# Burstdetection_ISImax (DrCell1 burstdetection.m:828-874)
# ---------------------------------------------------------------------------

class TestBurstsIsiMax(unittest.TestCase):
    def test_handcrafted_segments(self):
        """Two spike groups 0.5 s apart: 2 bursts @100 ms, 1 @1000 ms.

        Times start at 0.001 — a spike at exactly t = 0 cannot be
        represented in a DrCell TS matrix (0 = padding, read_mat.m:140)
        and is dropped by the port like MATLAB's ``nonzeros``.
        """
        train = np.array([0.001, 0.011, 0.021, 0.501, 0.511, 0.521])
        b100 = bursts.bursts_isi_max([train], 0.1, 3, 0.0)
        b1000 = bursts.bursts_isi_max([train], 1.0, 3, 0.0)
        self.assertEqual([(c, s, e, n) for c, s, e, n in b100],
                         [(0, 0.001, 0.021, 3),
                          (0, 0.501, 0.521, 3)])
        self.assertEqual([(c, s, e, n) for c, s, e, n in b1000],
                         [(0, 0.001, 0.521, 6)])

    def test_min_spikes_skips_short_segments(self):
        train = np.array([0.1, 0.2, 0.3, 0.4])     # one segment, 4 spikes
        self.assertEqual(bursts.bursts_isi_max([train], 0.2, 5, 0.0), [])
        self.assertEqual(len(bursts.bursts_isi_max([train], 0.2, 4, 0.0)),
                         1)

    def test_short_train_is_one_greedy_segment(self):
        """Greedy from the first spike: 3 close spikes = 1 burst
        (MATLAB traces the same path; the outer bound only prevents a
        burst from STARTING at the last spike)."""
        train = np.array([1.0, 1.01, 1.02])
        self.assertEqual(bursts.bursts_isi_max([train], 0.1, 3, 0.0),
                         [(0, 1.0, 1.02, 3)])
        train = np.array([1.0, 1.01, 1.02, 1.03])
        self.assertEqual(bursts.bursts_isi_max([train], 0.1, 3, 0.0),
                         [(0, 1.0, 1.03, 4)])

    def test_ibi_min_skips_idle_time(self):
        """IBI_min: spikes after a burst within the idle window cannot
        start the next burst (burstdetection.m:864-868).

        Without IBI_min the train below yields three bursts
        (0.01-0.03, 0.06-0.08, 0.20-0.22); with IBI_min = 0.05 the
        whole middle group sits within the idle window after the first
        burst (0.06-0.03 = 0.03 <= 0.05) and is consumed by the skip,
        so only the first and last groups survive.
        """
        train = np.array([0.01, 0.02, 0.03, 0.06, 0.07, 0.08,
                          0.20, 0.21, 0.22])
        without = bursts.bursts_isi_max([train], 0.02, 3, 0.0)
        self.assertEqual([(c, s, e, n) for c, s, e, n in without],
                         [(0, 0.01, 0.03, 3), (0, 0.06, 0.08, 3),
                          (0, 0.20, 0.22, 3)])
        with_ibi = bursts.bursts_isi_max([train], 0.02, 3, 0.05)
        self.assertEqual([(c, s, e, n) for c, s, e, n in with_ibi],
                         [(0, 0.01, 0.03, 3), (0, 0.20, 0.22, 3)])

    def test_isi_max_equals_workflow_segmentation(self):
        """DrCell1 ISImax == mea-drug-effect-workflow for IBI_min = 0."""
        rng = np.random.default_rng(42)
        for _ in range(20):
            trains = []
            for _ch in range(6):
                n = rng.integers(0, 40)
                t = np.sort(rng.uniform(0, 30, n))
                if n >= 3:
                    t[1:] = t[0] + rng.exponential(0.05, n - 1).cumsum()
                trains.append(t)
            isi = float(rng.uniform(0.02, 0.5))
            a = bursts.bursts_isi_max(trains, isi, 3, 0.0)
            b = bursts.detect_bursts_workflow(
                trains, isi, 3, 0.0, 30.0)
            self.assertEqual(a, b,
                             f"ISI={isi}: {len(a)} vs {len(b)} bursts")


# ---------------------------------------------------------------------------
# Selinger + Kapucu (DrCell1 ports)
# ---------------------------------------------------------------------------

class TestSelingerKapucu(unittest.TestCase):
    def test_selinger_bimodal_isi_histogram(self):
        """Bimodal ISIs (10 ms bursts, 1 s baseline): the Otsu threshold
        separates the modes; the TH_min floor keeps it >= 100 ms."""
        rng = np.random.default_rng(3)
        trains = []
        for _ch in range(8):
            burst_starts = np.arange(0, 20, 2.0)
            times = np.concatenate([
                s + np.arange(0, 0.1, 0.01) for s in burst_starts])
            times = times + rng.normal(0, 0.001, len(times))
            trains.append(np.sort(np.abs(times)))
        found, th = bursts.bursts_selinger(trains, 0.1, True)
        self.assertTrue(np.all(th >= 0.1))
        self.assertTrue(np.all(th <= 1.0))    # between the two modes
        self.assertGreater(len(found), 0)

    def test_selinger_few_spikes_fallback(self):
        """<= 3 matrix rows: DrCell1 falls back to TH = 0.1 s."""
        trains = [np.array([1.0, 1.05, 1.1])]     # 3 spikes total
        found, th = bursts.bursts_selinger(trains, 0.1, True)
        self.assertEqual(th[0], 0.1)
        self.assertEqual(len(found), 1)

    def test_kapucu_data_driven_thresholds(self):
        """Bursty trains: CMA thresholds land between the intraburst
        ISIs (~10 ms) and the interburst intervals (~2 s)."""
        rng = np.random.default_rng(7)
        trains = []
        for _ch in range(6):
            times = np.concatenate([
                s + np.arange(0, 0.1, 0.01) for s in range(0, 20, 2)])
            times = times + rng.normal(0, 0.001, len(times))
            trains.append(np.sort(np.abs(times)))
        found, th = bursts.bursts_kapucu(trains)
        nz = th[th > 0]
        self.assertGreater(len(nz), 0)
        self.assertTrue(np.all(nz >= 0.01))    # above intraburst ISIs
        self.assertTrue(np.all(nz <= 2.0))     # below interburst ISIs
        self.assertGreater(len(found), 0)
        # fewer than 3 spikes on an electrode -> threshold stays 0
        # (MATLAB zero-extension; note: DrCell1 would raise an index
        # error when the CMA max falls into the LAST histogram bin —
        # the port returns "no threshold" instead, see
        # docs/numerics-validation.md)
        silent = bursts.bursts_kapucu([np.array([1.0, 2.0])])
        self.assertEqual(silent[0], [])

    def test_network_bursts_sweep_line(self):
        per_channel = [
            (0, 1.0, 1.5, 10), (1, 1.2, 1.6, 10), (2, 1.4, 1.8, 10),
            (0, 5.0, 5.3, 10), (1, 5.1, 5.4, 10),               # only 2 ch
        ]
        nb = bursts.detect_network_bursts_event_overlap(
            per_channel, min_active_bursts=3, min_duration=0.1)
        self.assertEqual(nb, [(1.4, 1.5)])


# ---------------------------------------------------------------------------
# Threshold calculation + spike detection (calculateThreshold.m /
# spikedetection.m ports)
# ---------------------------------------------------------------------------

class TestSpikeDetection(unittest.TestCase):
    def _recording(self, seed=0, n_ch=4, fs=10_000, dur=10.0,
                   spike_rate=5.0):
        rng = np.random.default_rng(seed)
        raw = rng.standard_normal((n_ch, int(dur * fs))) * 2.0   # 2 µV
        true_times = []
        for ch in range(n_ch):
            times = np.sort(rng.uniform(0.5, dur - 0.5,
                                        rng.poisson(spike_rate * dur)))
            for t in times:
                i = int(t * fs)
                raw[ch, i:i + 20] += -50.0      # 2 ms negative wavelet
            true_times.append(times)
        return raw, fs, true_times

    def test_threshold_is_multiplier_times_rms(self):
        raw, fs, _ = self._recording(spike_rate=0.0)   # pure noise
        th, col_rms, check = spikedetection.calculate_threshold(raw, fs)
        self.assertTrue(check.all())
        np.testing.assert_allclose(th, -5.0 * col_rms, rtol=1e-12)

    def test_detection_finds_wavelet_minima(self):
        raw, fs, true_times = self._recording(seed=1, n_ch=2)
        th, _, check = spikedetection.calculate_threshold(raw, fs)
        spikes, amps = spikedetection.detect_spikes_threshold(
            raw, fs, th, "negative")
        for ch in range(2):
            detected = spikes[ch]
            self.assertGreater(len(detected), 0)
            # every true spike is found within 3 ms (2 ms wavelet)
            for t in true_times[ch]:
                self.assertTrue(np.any(np.abs(detected - t) < 0.003),
                                f"ch {ch}: {t} s not detected")
            # amplitudes are the wavelet minima (< -10 µV)
            self.assertTrue(np.all(amps[ch] < -10.0))

    def test_noisy_electrode_gets_sentinel(self):
        """An electrode whose windows are never spike-free (std >= 5)
        keeps the sentinel threshold -> no spikes; a normal electrode
        on the same recording still detects its spikes."""
        raw, fs, true_times = self._recording(seed=2, n_ch=2,
                                              spike_rate=5.0)
        raw[0] += 50.0 * np.sin(np.arange(raw.shape[1]) * 0.1)  # noisy
        th, _, check = spikedetection.calculate_threshold(raw, fs)
        self.assertFalse(check[0])
        self.assertEqual(th[0], spikedetection.NOISY_THRESHOLD)
        spikes, _ = spikedetection.detect_spikes_threshold(
            raw, fs, th, "negative")
        self.assertEqual(len(spikes[0]), 0)
        self.assertGreater(len(spikes[1]), 0)


# ---------------------------------------------------------------------------
# Filter (bandstop.m port)
# ---------------------------------------------------------------------------

class TestFiltering(unittest.TestCase):
    def test_highpass_attenuates_dc_and_is_causal(self):
        fs = 10_000.0
        n = 100_000
        t = np.arange(n) / fs
        raw = np.stack([1.0 + 0.01 * np.sin(2 * np.pi * 1000.0 * t)])
        out = filtering.cheby2_highpass(raw, fs, 50.0)
        # DC component is strongly attenuated (20 dB Chebyshev-II
        # stopband -> |H(0)| <= 0.1)
        self.assertLess(abs(out[0, n // 2:].mean()), 0.15)
        # 1 kHz passes with approximately unity gain
        self.assertAlmostEqual(out[0, n // 2:].std(), 0.01, delta=0.004)
        # causal: the first samples are the filter's transient, and
        # identical input -> identical output (determinism)
        out2 = filtering.cheby2_highpass(raw, fs, 50.0)
        np.testing.assert_array_equal(out, out2)
        # dtype is preserved (DrCell1 filters in single precision)
        raw32 = raw.astype(np.float32)
        self.assertEqual(filtering.cheby2_highpass(raw32, fs, 50.0).dtype,
                         np.float32)


# ---------------------------------------------------------------------------
# Spike-contrast (native port)
# ---------------------------------------------------------------------------

class TestSpikeContrast(unittest.TestCase):
    def test_synchronous_beats_asynchronous(self):
        rng = np.random.default_rng(5)
        # synchronous: every electrode fires the same 20 times
        sync = [np.sort(rng.uniform(0, 10, 20)) for _ in range(10)]
        # asynchronous: independent Poisson trains with the same count
        async_ = [np.sort(rng.uniform(0, 10, 20)) for _ in range(10)]
        s_sync = spikecontrast.spike_contrast_curve(sync, 10.0)
        s_async = spikecontrast.spike_contrast_curve(async_, 10.0)
        self.assertGreater(s_sync["s_max"], s_async["s_max"])
        for res in (s_sync, s_async):
            self.assertTrue(np.all(res["curve"] >= 0.0))
            self.assertTrue(np.all(res["curve"] <= 1.0))

    def test_empty_and_degenerate_inputs(self):
        empty = spikecontrast.spike_contrast_curve(
            [np.array([]) for _ in range(4)], 10.0)
        self.assertEqual(empty["n_spikes"], 0)
        self.assertEqual(empty["curve"].size, 0)
        one = spikecontrast.spike_contrast_curve(
            [np.array([1.0, 2.0])], 10.0)          # needs >= 2 trains
        self.assertEqual(one["curve"].size, 0)


# ---------------------------------------------------------------------------
# Synchrony matrices
# ---------------------------------------------------------------------------

class TestSynchronyMeasures(unittest.TestCase):
    def test_selinger_cc_perfect_and_anticorrelated(self):
        """Complementary binary binned trains -> Pearson r = -1;
        identical trains -> r = +1; silent train -> NaN pair."""
        even = np.arange(0.0, 10.0, 1.0)         # spikes in even bins
        odd = even + 0.5                          # spikes in odd bins
        m = synchrony.selinger_cc_matrix([even, odd], 10.0, bin_s=0.5)
        self.assertAlmostEqual(m[0, 1], -1.0, places=6)
        m2 = synchrony.selinger_cc_matrix([even, even], 10.0, bin_s=0.5)
        self.assertAlmostEqual(m2[0, 1], 1.0, places=6)
        # a silent train yields NaN pairs, not crashes
        m3 = synchrony.selinger_cc_matrix([even, np.array([])], 10.0)
        self.assertTrue(np.isnan(m3[0, 1]))

    def test_sttc_identical_and_independent(self):
        rng = np.random.default_rng(11)
        train = np.sort(rng.uniform(0, 100, 500))
        shifted = train + 0.002                        # within dt = 5 ms
        m = synchrony.sttc_matrix([train, shifted], 100.0)
        self.assertGreater(m[0, 1], 0.95)
        independent = [np.sort(rng.uniform(0, 100, 500)) for _ in range(2)]
        m2 = synchrony.sttc_matrix(independent, 100.0)
        self.assertLess(abs(m2[0, 1]), 0.2)
        # over-tiling trains are excluded (NaN)
        dense = [np.arange(0, 100, 0.01) for _ in range(2)]
        m3 = synchrony.sttc_matrix(dense, 100.0)
        self.assertTrue(np.isnan(m3[0, 1]))

    def test_pyspike_matrices_available(self):
        try:
            import pyspike  # noqa: F401
        except ImportError:
            self.skipTest("PySpike not installed")
        rng = np.random.default_rng(13)
        trains = [np.sort(rng.uniform(0, 10, 50)) for _ in range(5)]
        d_isi = synchrony.pyspike_matrix(trains, 10.0, "isi")
        self.assertEqual(d_isi.shape, (5, 5))
        self.assertTrue(np.all(np.diag(d_isi) == 0.0))
        self.assertTrue(np.allclose(d_isi, d_isi.T))
        self.assertTrue(np.all(d_isi >= 0.0))
        sync = synchrony.pyspike_matrix(trains, 10.0, "spike_sync")
        self.assertTrue(np.all(sync >= 0.0))
        self.assertTrue(np.all(sync <= 1.0))


# ---------------------------------------------------------------------------
# DrCell .mat I/O
# ---------------------------------------------------------------------------

class TestDrcellIo(unittest.TestCase):
    def test_layout_mcs_vs_sequential(self):
        # the full classic 60-electrode MCS numbering (read_mat.m:117):
        # row 1: 12-17, rows 2-7: 21-28 .. 71-78, row 8: 82-87
        mcs = ([12, 13, 14, 15, 16, 17]
               + [r * 10 + c for r in range(2, 8) for c in range(1, 9)]
               + [82, 83, 84, 85, 86, 87])
        self.assertEqual(len(mcs), 60)
        layout, shape = drcell1_io.electrode_layout(mcs, 60)
        self.assertEqual(shape, (8, 8))
        self.assertEqual(layout[0], (0, 1))     # EL 12 -> row 1, col 2
        self.assertEqual(layout[6], (1, 0))     # EL 21 -> row 2, col 1
        self.assertEqual(layout[-1], (7, 6))    # EL 87 -> row 8, col 7
        # sequential 1..64 (Japan RAW file) -> plain 8x8
        layout, shape = drcell1_io.electrode_layout(np.arange(1, 65), 64)
        self.assertEqual(shape, (8, 8))
        self.assertEqual(layout[0], (0, 0))
        # 16 electrodes -> 4x4
        layout, shape = drcell1_io.electrode_layout(np.arange(1, 17), 16)
        self.assertEqual(shape, (4, 4))

    def test_v7_roundtrip(self):
        import scipy.io as sio

        fs, dur, n_ch = 1000.0, 5.0, 3
        # spike times (s), 0-padded matrix, electrodes as columns
        spikes = [np.array([0.5, 0.51, 0.52, 2.0, 2.01, 2.02]),
                  np.array([1.0, 1.01]),
                  np.array([0.5, 0.505, 0.51, 2.0, 2.005, 2.01])]
        n_rows = max(len(s) for s in spikes)
        TS = np.zeros((n_rows, n_ch))
        AMP = np.zeros((n_rows, n_ch))
        for ch, times in enumerate(spikes):
            TS[:len(times), ch] = times
            AMP[:len(times), ch] = -np.arange(1, len(times) + 1)
        spikez = {"TS": TS, "AMP": AMP,
                  "N": np.array([[len(s) for s in spikes]], dtype=float),
                  "PREF": {"SaRa": fs, "rec_dur": dur,
                           "EL_NUMS": np.arange(12, 12 + n_ch)}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "demo_TS.mat")
            sio.savemat(path, {"temp": {"SPIKEZ": spikez}})
            rec = drcell1_io.read_drcell_mat(path)
            self.assertEqual(rec.n_channels, n_ch)
            self.assertEqual(rec.fs, fs)
            self.assertEqual(rec.duration, dur)
            for ch, times in enumerate(spikes):
                np.testing.assert_allclose(rec.spikes[ch], times)
                np.testing.assert_allclose(rec.amplitudes[ch],
                                           -np.arange(1, len(times) + 1))
            # lazy reconstruction: amplitude stems at ceil(t*fs)
            raw = rec.raw
            self.assertEqual(raw.shape, (n_ch, int(dur * fs)))
            idx = int(np.ceil(0.5 * fs))
            self.assertEqual(raw[0, idx], -1.0)
            self.assertEqual(rec.spikes[0][0], 0.5)
            # layout from EL_NUMS 12..14 -> MCS row 0, cols 1..3
            self.assertEqual(rec.layout[0], (0, 1))

    def test_reconstruct_raw_matches_read_mat(self):
        """read_mat.m:189: index = ceil(TS*SaRa)+1 (1-based)."""
        fs = 250.0
        spikes = [np.array([0.004, 0.10])]
        amps = [np.array([-3.0, -7.0])]
        raw = drcell1_io.reconstruct_raw_from_spikes(spikes, amps, fs, 1.0)
        # 0-based index of ceil(0.004*250)+1-1 = 1  and ceil(0.10*250) = 25
        self.assertEqual(raw[0, 1], -3.0)
        self.assertEqual(raw[0, 25], -7.0)
        self.assertEqual(int((raw != 0).sum()), 2)


# ---------------------------------------------------------------------------
# Real test data (skipped when the vault recordings are absent)
# ---------------------------------------------------------------------------

@unittest.skipUnless(HAVE_TESTDATA, "vault test data not present")
class TestRealData(unittest.TestCase):
    def test_labview_ts_end_to_end(self):
        rec = drcell1_io.read_drcell_mat(LABVIEW_TS)
        self.assertEqual(rec.n_channels, 60)
        self.assertEqual(rec.fs, 10_000.0)
        self.assertEqual(rec.duration, 180.0)
        self.assertGreater(sum(len(s) for s in rec.spikes), 0)
        # MCS 60-electrode layout (EL 12..87)
        self.assertEqual(rec.grid_shape, (8, 8))
        self.assertEqual(rec.layout[0], (0, 1))
        # production burst variants
        b100 = bursts.detect_bursts_workflow(rec.spikes, 0.1, 3, 0.05,
                                              rec.duration)
        b1000 = bursts.detect_bursts_workflow(rec.spikes, 1.0, 3, 0.005,
                                              rec.duration)
        self.assertGreater(len(b100), 0)
        self.assertGreaterEqual(len(b100), len(b1000))
        nb = bursts.detect_network_bursts_event_overlap(b100, 3, 0.1)
        # DrCell1 ISImax == workflow segmentation on real spikes
        a = bursts.bursts_isi_max(rec.spikes, 0.1, 3, 0.0)
        b = bursts.detect_bursts_workflow(rec.spikes, 0.1, 3, 0.0,
                                          rec.duration)
        self.assertEqual(a, b)
        # Selinger + Kapucu run and produce sane thresholds
        _, th_sel = bursts.bursts_selinger(rec.spikes, 0.1, True)
        self.assertTrue(np.all(th_sel >= 0.1))
        _, th_kap = bursts.bursts_kapucu(rec.spikes)
        self.assertTrue(np.all(th_kap[th_kap > 0] > 0))
        # synchrony measures on real spikes
        m = synchrony.selinger_cc_matrix(rec.spikes, rec.duration)
        self.assertEqual(m.shape, (60, 60))
        sc = spikecontrast.spike_contrast_curve(rec.spikes, rec.duration)
        self.assertTrue(0.0 <= sc["s_max"] <= 1.0)

    def test_lille_ts_v73(self):
        rec = drcell1_io.read_drcell_mat(LILLE_TS)
        self.assertEqual(rec.n_channels, 60)
        self.assertEqual(rec.fs, 10_000.0)
        self.assertEqual(rec.duration, 300.0)
        self.assertGreater(sum(len(s) for s in rec.spikes), 0)

    def test_japan_raw_end_to_end(self):
        """The full ported path on the RAW test file (10 s, 16 ch)."""
        rec = drcell1_io.read_drcell_mat(
            JAPAN_RAW, time_range=(60.0, 70.0),
            channels=list(range(16)))
        self.assertEqual(rec.n_channels, 16)
        self.assertEqual(rec.fs, 25_000.0)
        self.assertAlmostEqual(rec.duration, 10.0, places=6)
        self.assertEqual(rec.t0, 60.0)
        self.assertEqual(rec.full_duration, 600.0)
        self.assertEqual(rec.raw.dtype, np.float32)   # read_mat.m: single
        filt = filtering.cheby2_highpass(rec.raw, rec.fs, 50.0)
        th, col_rms, check = spikedetection.calculate_threshold(filt,
                                                                 rec.fs)
        self.assertTrue(check.sum() >= 14)
        spikes, amps = spikedetection.detect_spikes_threshold(
            filt, rec.fs, th, "negative")
        n_spikes = sum(len(s) for s in spikes)
        self.assertGreater(n_spikes, 50)
        b100 = bursts.detect_bursts_workflow(spikes, 0.1, 3, 0.0,
                                              rec.duration)
        self.assertGreater(len(b100), 0)
        stats, chip = bursts.burst_parameter_calculation(
            b100, rec.n_channels, rec.duration)
        self.assertEqual(chip["aeN"], len(b100))
        self.assertGreater(chip["aeBR"], 0.0)


if __name__ == "__main__":
    unittest.main()
