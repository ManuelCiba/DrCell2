"""Headless smoke tests for the DrCell2 GUI skeleton (round 2).

Run::

    QT_QPA_PLATFORM=offscreen python -m unittest discover -s drcell2/tests

Creates the full window offscreen and checks the structural contract:
tabs / plot styles / themes / mode filtering / detection variants,
the theme default + persistence, WCAG contrast of all themes, and the
round-2 "plot into the currently active recording view" wiring.
No analysis code beyond the demo ISI-threshold burst detector is
executed — GUI skeleton only.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from drcell2.gui import actions, detection, plotstyles, views  # noqa: E402
from drcell2.gui.app import MainWindow  # noqa: E402
from drcell2.gui.theme import (  # noqa: E402
    CONTRAST_PAIRS,
    THEMES,
    color_hue,
    contrast_ratio,
)

from PIL import Image  # noqa: E402
import numpy as np  # noqa: E402


class TestGuiSkeleton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # hermetic settings file so theme-persistence tests don't touch
        # the developer's real config
        cls._tmp = tempfile.TemporaryDirectory()
        os.environ["DRCELL2_SETTINGS"] = os.path.join(cls._tmp.name,
                                                     "settings.json")
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyle("Fusion")
        cls.win = MainWindow(demo=True)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        cls._tmp.cleanup()

    def test_structure(self):
        self.assertEqual(self.win.tabs.count(), len(actions.TABS))
        self.assertEqual(len(self.win.view_instances),
                         len(plotstyles.all_styles()))
        self.assertGreaterEqual(len(actions.all_actions()), 25)

    def test_mode_filtering(self):
        neuron_ids = {a.id for a in actions.actions_for("Spike Detection",
                                                        "neuron")}
        cardio_ids = {a.id for a in actions.actions_for("Spike Detection",
                                                        "cardio")}
        self.assertIn("spike.sttw", neuron_ids)
        self.assertIn("spike.combined", neuron_ids)
        self.assertNotIn("spike.sttw", cardio_ids)
        self.assertNotIn("spike.combined", cardio_ids)
        self.assertIn("spike.cardio_beats", cardio_ids)
        self.assertNotIn("spike.cardio_beats", neuron_ids)

    def test_signal_rows_page_setting(self):
        """DrCell1 radio_fouralltime: 4 rows visible, scrollable over all.

        The page size must be an explicit setting (default 4 rows at
        80 px), not an accident of window height; the canvas itself
        always covers every electrode.
        """
        view = views.SignalRowsView(views.DemoRecording())
        try:
            self.assertEqual(view.rows_visible, 4)      # DrCell1 default
            self.assertEqual(view.row_height_px, 80)
            self.assertEqual(view.page_rows(), 4)
            self.assertEqual(view.page_height(), 4 * 80)
            # canvas covers ALL electrodes, one row per electrode
            n = view.recording.n_channels
            self.assertEqual(view.canvas.minimumHeight(), 80 * n)
            # viewport is fixed to exactly one page
            self.assertEqual(view._scroll.minimumHeight(), 4 * 80)
            self.assertEqual(view._scroll.maximumHeight(), 4 * 80)
            # the spinbox drives the page size
            view.rows_spin.setValue(8)
            self.assertEqual(view.rows_visible, 8)
            self.assertEqual(view._scroll.maximumHeight(), 8 * 80)
            # spinbox range is clamped to the channel count
            view.rows_spin.setValue(10_000)
            self.assertEqual(view.rows_visible, n)
            self.assertEqual(view.page_rows(), n)
        finally:
            view.deleteLater()

    # ---------------------------------------------------------------- themes
    def test_themes_exist(self):
        self.assertEqual(len(THEMES), 4)
        self.assertIn("drcell-light", THEMES)
        self.assertIn("drcell-dark", THEMES)
        self.assertIn("mauve-light", THEMES)
        self.assertIn("mauve-dark", THEMES)
        # the round-1 "ubuntu" ids are gone for good
        self.assertNotIn("ubuntu-light", THEMES)
        self.assertNotIn("ubuntu-dark", THEMES)

    def test_default_theme_is_drcell_dark(self):
        """Round 2: drcell-dark is the default on first start."""
        from drcell2.gui.theme import DEFAULT_THEME, load_theme_setting
        self.assertEqual(DEFAULT_THEME, "drcell-dark")
        # fresh settings file (no theme key) -> default
        path = os.environ["DRCELL2_SETTINGS"]
        had = os.path.exists(path)
        backup = open(path).read() if had else None
        try:
            if had:
                os.remove(path)
            self.assertEqual(load_theme_setting(), "drcell-dark")
        finally:
            if backup is not None:
                with open(path, "w") as fh:
                    fh.write(backup)
        # the shared window started with the default, selector included
        self.assertEqual(self.win.theme_mgr.current.name, "drcell-dark")
        self.assertEqual(self.win.theme_combo.currentData(), "drcell-dark")

    def test_theme_persistence(self):
        """The selected theme survives a restart (settings store)."""
        win = MainWindow(demo=True)
        try:
            win._set_theme("mauve-dark")
            self.assertEqual(win.theme_mgr.current.name, "mauve-dark")
        finally:
            win.close()
        win2 = MainWindow(demo=True)
        try:
            self.assertEqual(win2.theme_mgr.current.name, "mauve-dark")
            self.assertEqual(win2.theme_combo.currentData(), "mauve-dark")
        finally:
            win2.close()
            win2._set_theme("drcell-dark")   # leave a clean state

    def test_theme_contrast(self):
        """WCAG AA (>= 4.5:1) for every documented text/background pair."""
        for name, theme in THEMES.items():
            for fg_attr, bg_attr in CONTRAST_PAIRS:
                ratio = contrast_ratio(getattr(theme, fg_attr),
                                       getattr(theme, bg_attr))
                self.assertGreaterEqual(
                    ratio, 4.5,
                    f"{name}: {fg_attr} on {bg_attr} = {ratio:.2f}")

    def test_mauve_has_no_orange(self):
        """The renamed pink/purple themes contain no orange at all."""
        yaru_orange = "#E95420"
        for name in ("mauve-light", "mauve-dark"):
            theme = THEMES[name]
            for attr in ("accent", "accent2", "plot_accent", "plot_accent2",
                         "selection"):
                color = getattr(theme, attr)
                self.assertNotEqual(color.lower(), yaru_orange.lower())
                hue = color_hue(color)
                # pink/purple band (250°-340°); orange sits at ~20-45°
                self.assertTrue(
                    250.0 <= hue <= 340.0,
                    f"{name}.{attr} = {color} has hue {hue:.0f}° — not "
                    f"pink/purple")

    def test_theme_recolors_window(self):
        from drcell2.gui.theme import ThemeManager

        mgr = ThemeManager(self.app)
        with tempfile.TemporaryDirectory() as tmp:
            def shot(name):
                path = os.path.join(tmp, name)
                self.win.grab().save(path)
                img = np.array(Image.open(path).convert("RGB")).astype(int)
                return img

            self.win._set_theme("drcell-light")
            self.app.processEvents()
            light = shot("light.png")
            self.win._set_theme("drcell-dark")
            self.app.processEvents()
            dark = shot("dark.png")

            def frac(img, rgb, tol=90):
                return float((np.abs(img - rgb).sum(axis=2) < tol).mean())

            self.assertGreater(frac(light, [0xEE, 0xF1, 0xF4]), 0.5)
            self.assertGreater(frac(dark, [0x23, 0x26, 0x29]), 0.5)
            self.assertLess(frac(dark, [0xEE, 0xF1, 0xF4]), 0.1)
        mgr.apply("drcell-dark")
        self.win._set_theme("drcell-dark")

    # -------------------------------------------------------- plot-style registry
    def test_plotstyle_registry(self):
        styles = {s.id: s for s in plotstyles.all_styles()}
        expected = {"raw-all", "raw-rows", "raster", "pairwise-synchrony",
                    "spike-contrast", "graph", "feature-map"}
        self.assertEqual(set(styles), expected)
        # Manuel's five families, each with the sub-options he listed
        self.assertEqual(styles["raster"].overlay_kinds,
                         ("burst", "network_burst"))
        self.assertIn("spikes", styles["raw-all"].overlay_kinds)
        self.assertIn("burst", styles["raw-all"].overlay_kinds)
        self.assertIn("network_burst", styles["raw-all"].overlay_kinds)
        self.assertEqual(styles["pairwise-synchrony"].overlay_kinds,
                         ("synchrony",))
        self.assertEqual(styles["spike-contrast"].overlay_kinds,
                         ("spike_contrast",))
        self.assertEqual(styles["graph"].overlay_kinds, ("graph",))
        for sid in ("pairwise-synchrony", "spike-contrast", "graph"):
            self.assertTrue(styles[sid].exclusive)
        self.assertFalse(styles["raster"].exclusive)
        # every factory must build a working view on demo data
        rec = views.DemoRecording()
        app = QApplication.instance()
        for style in plotstyles.all_styles():
            view = style.factory(rec)
            try:
                view.resize(900, 600)
                view.show()
                app.processEvents()
                self.assertIsNotNone(view.fig)
                self.assertGreater(len(view.fig.get_axes()), 0)
            finally:
                view.close()
                view.deleteLater()
        # labels are unique (sidebar dropdown)
        labels = [s.label for s in plotstyles.all_styles()]
        self.assertEqual(len(labels), len(set(labels)))

    # --------------------------------------------------- detection variants
    def test_detection_variant_registry(self):
        variants = {v.id: v for v in detection.all_variants()}
        # Manuel's production defaults (mea-drug-effect-workflow script_2_1)
        self.assertIn("bursts_100ms", variants)
        self.assertIn("bursts_1000ms", variants)
        self.assertEqual(variants["bursts_100ms"].params["isi_max_ms"], 100.0)
        self.assertEqual(variants["bursts_1000ms"].params["isi_max_ms"], 1000.0)
        self.assertEqual(variants["bursts_100ms"].params["min_spikes"], 3)
        self.assertEqual(variants["bursts_1000ms"].params["min_burst_rate_hz"], 0.005)
        # custom, user-parameterised detectors exist for both families
        self.assertTrue(variants["bursts_custom"].custom)
        self.assertTrue(variants["network_bursts_custom"].custom)
        self.assertIn("network_bursts_100ms", variants)
        self.assertIn("network_bursts_1000ms", variants)
        # variants become plottable buttons on the renamed tab
        self.assertIn("Feature calculation", actions.TABS)
        self.assertNotIn("Postprocessing", actions.TABS)
        fc = {a.id: a for a in actions.actions_for("Feature calculation",
                                                 "neuron")}
        for vid in ("bursts_100ms", "bursts_1000ms", "bursts_custom",
                    "network_bursts_100ms", "network_bursts_1000ms",
                    "network_bursts_custom"):
            self.assertIn(vid, fc)
            self.assertTrue(fc[vid].plottable)

    def test_detection_variants_run_on_demo_data(self):
        """The demo ISI-threshold port behaves like the production rule.

        Small handcrafted spike train: two spike groups 0.5 s apart.
        With ISI_max = 100 ms they are two bursts; with 1000 ms one.
        """
        train = np.array([0.00, 0.01, 0.02, 0.50, 0.51, 0.52])
        bursts_100 = detection.detect_bursts_isi_threshold(
            [train], isi_max_s=0.1, min_spikes=3, min_burst_rate_hz=0.0,
            duration_s=10.0)
        bursts_1000 = detection.detect_bursts_isi_threshold(
            [train], isi_max_s=1.0, min_spikes=3, min_burst_rate_hz=0.0,
            duration_s=10.0)
        self.assertEqual(len(bursts_100), 2)
        self.assertEqual(len(bursts_1000), 1)
        self.assertEqual(bursts_100[0][0], 0)          # channel
        self.assertAlmostEqual(bursts_100[0][1], 0.00)  # start
        self.assertAlmostEqual(bursts_100[0][2], 0.02)  # end
        # min-spikes filter: groups of 2 are not bursts
        bursts_min5 = detection.detect_bursts_isi_threshold(
            [train], isi_max_s=0.1, min_spikes=5, min_burst_rate_hz=0.0,
            duration_s=10.0)
        self.assertEqual(len(bursts_min5), 0)
        # event-overlap network bursts: 3 channels bursting together
        per_channel = [
            (0, 1.0, 1.5, 10), (1, 1.2, 1.6, 10), (2, 1.4, 1.8, 10),
            (0, 5.0, 5.3, 10), (1, 5.1, 5.4, 10),               # only 2 ch
        ]
        nb = detection.detect_network_bursts_event_overlap(
            per_channel, min_active_bursts=3, min_duration_s=0.1)
        self.assertEqual(len(nb), 1)
        self.assertAlmostEqual(nb[0][0], 1.4)   # starts when 3rd channel joins
        self.assertAlmostEqual(nb[0][1], 1.5)   # ends when 1st channel stops

        # end-to-end through the action runner on the demo recording
        rec = views.DemoRecording()
        b100 = detection.detect_bursts_isi_threshold(
            rec.spikes, 0.1, 3, 0.05, rec.duration)
        b1000 = detection.detect_bursts_isi_threshold(
            rec.spikes, 1.0, 3, 0.005, rec.duration)
        self.assertGreater(len(b100), 0)
        self.assertGreater(len(b1000), 0)
        # the 1000 ms variant merges more -> fewer, longer bursts
        self.assertGreaterEqual(len(b100), len(b1000))
        self.assertGreater(max(b[2] - b[1] for b in b1000),
                            max(b[2] - b[1] for b in b100))

    def test_plot_into_view_wiring(self):
        """Run + ticked 'plot' checkbox -> overlay in the active view."""
        # raster style active
        self.win.view_combo.setCurrentIndex(
            [s.id for s in plotstyles.all_styles()].index("raster"))
        self.app.processEvents()
        spec = actions.action_by_id("bursts_100ms")
        msg = spec.run({ps.key: ps.default for ps in spec.params},
                       context={"window": self.win, "plot_into_view": True})
        self.assertIn("bursts", msg)
        self.assertIn("bursts_100ms", self.win.results)
        self.assertIn("bursts_100ms",
                      self.win.style_overlays["raster"])
        # the raster view draws it
        raster = self.win.view_instances[
            [s.id for s in plotstyles.all_styles()].index("raster")]
        labels = [r.label for r in raster._enabled_results(("burst",))]
        self.assertTrue(any("100 ms" in l for l in labels))
        # exclusive style: running a second measure replaces the first
        self.win.view_combo.setCurrentIndex(
            [s.id for s in plotstyles.all_styles()].index(
                "pairwise-synchrony"))
        self.app.processEvents()
        actions.action_by_id("sync.selinger_cc").run(
            {}, context={"window": self.win, "plot_into_view": True})
        self.assertEqual(self.win.style_overlays["pairwise-synchrony"],
                         {"sync.selinger_cc"})
        actions.action_by_id("sync.sttc").run(
            {}, context={"window": self.win, "plot_into_view": True})
        self.assertEqual(self.win.style_overlays["pairwise-synchrony"],
                         {"sync.sttc"})
        # a result the active style cannot show -> hint, no overlay, no
        # silent style switch
        self.win._status_message = ""
        actions.action_by_id("sync.spike_contrast").run(
            {}, context={"window": self.win, "plot_into_view": True})
        self.assertIn("cannot show", self.win._status_message)
        self.assertNotIn("spike_contrast",
                         self.win.style_overlays["pairwise-synchrony"])
        # the tab page carries a "plot" checkbox for plottable actions
        fc_index = actions.TABS.index("Feature calculation")
        self.win.tabs.setCurrentIndex(fc_index)
        from PySide6.QtWidgets import QCheckBox
        flags = [cb for cb in self.win.tabs.widget(fc_index).findChildren(
            QCheckBox) if cb.objectName() == "PlotFlag"]
        self.assertGreaterEqual(len(flags), 8)   # variants + sync measures
        flags[0].setChecked(True)
        self.assertTrue(any(self.win.plot_flags.values()))


# ---------------------------------------------------------------------------
# Round 2.1: the real portation path through the GUI (skipped when the
# vault test recordings are absent)
# ---------------------------------------------------------------------------

_TESTDATA = "/home/mc/Research/ObsidianVault/Projects/DrCell2/Testdata"
_JAPAN_RAW = os.path.join(_TESTDATA, "Japan-to-DrCell1",
                          "01_pre_spon_RAW.mat")
_LABVIEW_TS = os.path.join(_TESTDATA, "Labview-to-DrCell1",
                           "1-well_60el-per-well",
                           "000uM_180s_merged_TS.mat")


@unittest.skipUnless(os.path.isfile(_JAPAN_RAW),
                     "vault test data not present")
class TestRealDataThroughGui(unittest.TestCase):
    """Load a real RAW file, run filter + spike detection + bursts via
    the action registry and check the views pick everything up."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        os.environ["DRCELL2_SETTINGS"] = os.path.join(cls._tmp.name,
                                                     "settings.json")
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyle("Fusion")
        cls.win = MainWindow(demo=False)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        cls._tmp.cleanup()

    def _run(self, action_id, params=None):
        spec = actions.action_by_id(action_id)
        values = params if params is not None else \
            {ps.key: ps.default for ps in spec.params}
        return spec.run(values, context={"window": self.win,
                                         "plot_into_view": True})

    def test_import_filter_detect_bursts(self):
        # 1) import a 10 s / 16-channel window of the Japan RAW file
        msg = self._run("data.import", {
            "path": _JAPAN_RAW, "time_start_s": 60.0, "time_end_s": 70.0,
            "channels": "1-16"})
        self.assertIn("Loaded", msg)
        rec = self.win.recording
        self.assertIsNotNone(rec)
        self.assertEqual(rec.n_channels, 16)
        self.assertEqual(rec.fs, 25000.0)
        self.assertEqual(rec.kind, "raw")
        self.assertIn("window 60–70 s", self.win.statusLeft.text())
        # views were rebuilt for the new recording (e.g. feature combo)
        fmap = self.win.view_instances[
            [s.id for s in plotstyles.all_styles()].index("feature-map")]
        self.assertEqual(fmap.combo.count(),
                         len(self.win.recording.features))

        # 2) DrCell1 preprocessing filter (in place)
        msg = self._run("prep.filter", {"enable": True, "f_edge": 50.0})
        self.assertIn("Filtered", msg)
        self.assertTrue(self.win.recording.filter_applied)

        # 3) DrCell1 threshold spike detection
        msg = self._run("spike.drcell_threshold",
                        {"threshold": 5.0, "polarity": "negative"})
        self.assertIn("spikes on", msg)
        self.assertGreater(sum(len(s) for s in
                               self.win.recording.spikes), 50)
        self.assertIn("spikes.threshold", self.win.results)

        # 4) both production burst variants on the real spikes — with
        # the raster style active so they land as raster overlays
        self.win.view_combo.setCurrentIndex(
            [s.id for s in plotstyles.all_styles()].index("raster"))
        self.app.processEvents()
        msg100 = self._run("bursts_100ms")
        msg1000 = self._run("bursts_1000ms")
        self.assertIn("bursts on", msg100)
        self.assertIn("bursts on", msg1000)
        self.assertIn("raw recording", msg100)   # honest provenance
        self.assertLessEqual({"bursts_100ms", "bursts_1000ms"},
                             self.win.style_overlays["raster"])
        # 5) Selinger + Kapucu (DrCell1 ports) run on real data
        self.assertIn("bursts on", self._run("bursts_selinger"))
        self.assertIn("bursts on", self._run("bursts_kapucu"))

    def test_ts_import_and_views(self):
        """A real TS file: spikes render in the raster without raw
        loading, and the Selinger CC action computes on them."""
        if not os.path.isfile(_LABVIEW_TS):
            self.skipTest("Labview TS file not present")
        msg = self._run("data.import", {"path": _LABVIEW_TS,
                                        "time_start_s": 0.0,
                                        "time_end_s": 0.0,
                                        "channels": ""})
        self.assertIn("Loaded", msg)
        rec = self.win.recording
        self.assertEqual(rec.kind, "ts")
        self.assertEqual(rec.n_channels, 60)
        self.assertGreater(sum(len(s) for s in rec.spikes), 0)
        # raster view draws the real spikes
        self.win.view_combo.setCurrentIndex(
            [s.id for s in plotstyles.all_styles()].index("raster"))
        self.app.processEvents()
        raster = self.win.view_instances[
            [s.id for s in plotstyles.all_styles()].index("raster")]
        self.assertGreater(len(raster.fig.get_axes()), 0)
        # synchrony action computes a real matrix
        msg = self._run("sync.selinger_cc")
        self.assertIn("computed on the loaded recording", msg)
        matrix = self.win.results["sync.selinger_cc"].data["matrix"]
        self.assertEqual(matrix.shape, (60, 60))


class TestLauncherShim(unittest.TestCase):
    """The repository-root run.py launcher (docs/getting-started.md)."""

    def test_run_py_help(self):
        """``python run.py --help`` prints the CLI and exits 0."""
        import subprocess
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        proc = subprocess.run(
            [sys.executable, str(repo_root / "run.py"), "--help"],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--load", proc.stdout)
        self.assertIn("DrCell2", proc.stdout)

    def test_run_py_missing_deps_hint(self):
        """A failing Qt import triggers run.py's libGL install hint."""
        import subprocess
        import tempfile
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            # a fake PySide6 whose submodules raise the exact ImportError
            # a stripped Linux box produces (missing libGL.so.1)
            fake = Path(tmp, "PySide6")
            fake.mkdir()
            (fake / "__init__.py").write_text("")
            for mod in ("QtCore", "QtGui", "QtWidgets"):
                (fake / f"{mod}.py").write_text(
                    'raise ImportError("libGL.so.1: cannot open shared '
                    'object file: No such file or directory")\n')
            proc = subprocess.run(
                [sys.executable, str(repo_root / "run.py"), "--help"],
                capture_output=True, text=True, timeout=120,
                env={**os.environ, "PYTHONPATH": str(tmp)})
        self.assertEqual(proc.returncode, 1)
        combined = proc.stderr + proc.stdout
        self.assertIn("could not load Qt", combined)
        self.assertIn("libgl1", combined)


if __name__ == "__main__":
    unittest.main()
