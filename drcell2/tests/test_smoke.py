"""Headless smoke test for the DrCell2 GUI skeleton.

Run::

    QT_QPA_PLATFORM=offscreen python -m unittest discover -s drcell2/tests

Creates the full window offscreen, checks the structural contract
(tabs/views/themes/mode filtering) and verifies that a theme actually
recolors the rendered window (pixel check on a screenshot).
No analysis code is executed — GUI skeleton only.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from drcell2.gui import actions  # noqa: E402
from drcell2.gui import views  # noqa: E402
from drcell2.gui.app import MainWindow  # noqa: E402
from drcell2.gui.theme import THEMES  # noqa: E402

from PIL import Image  # noqa: E402
import numpy as np  # noqa: E402


class TestGuiSkeleton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyle("Fusion")
        cls.win = MainWindow(demo=True)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def test_structure(self):
        self.assertEqual(self.win.tabs.count(), len(actions.TABS))
        self.assertEqual(len(self.win.view_instances), len(views.VIEW_CLASSES))
        self.assertGreaterEqual(len(actions.all_actions()), 15)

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

    def test_themes_exist(self):
        self.assertEqual(len(THEMES), 4)
        self.assertIn("drcell-light", THEMES)
        self.assertIn("ubuntu-dark", THEMES)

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
        mgr.apply("drcell-light")


if __name__ == "__main__":
    unittest.main()
