"""Headless interaction test for the NiceGUI PoC using nicegui.testing.

No browser involved — this drives the page builder, the interactive burst
controls (requirement c) and the long pipeline with progress (requirement d)
through NiceGUI's own simulation layer. (Replicates the internals of
nicegui.testing.user_simulation, importing the app module directly instead
of via runpy — the runpy/main_file path trips a NiceGUI 3.19 script-mode
guard for @ui.page apps; see docs/nicegui-evaluation.md §2.4.)

Run from the repo root with the nicegui venv:
    .venv-nicegui/bin/python prototypes/nicegui-poc/test_headless.py
Requires the real test data (DRCELL2_TESTDATA, default vault path).
"""

import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

# enter user-simulation mode BEFORE importing nicegui-based app code
os.environ["NICEGUI_USER_SIMULATION"] = "true"
sys.path.insert(0, HERE)

import httpx  # noqa: E402

from nicegui import core, ui  # noqa: E402
from nicegui.testing import User  # noqa: E402
from nicegui.testing.general import prepare_simulation  # noqa: E402


async def main() -> int:
    failures = []

    prepare_simulation()
    import app  # noqa: F401  (ui.run returns early in user-simulation mode)

    async with core.app.router.lifespan_context(core.app):
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(core.app),
                base_url="http://test") as client:
            user = User(client)
            loop = asyncio.get_event_loop()

            t0 = loop.time()
            await user.open("/")
            print(f"open('/') + auto-load: {loop.time() - t0:.2f}s")
            try:
                await user.should_see("9252 spikes")
                print("PASS: real recording loaded through drcell2.analysis")
            except AssertionError as e:
                failures.append(f"load: {e}")

            try:
                await user.should_see(
                    "bursts (workflow (ISI threshold), ISI 0.100s)")
                print("PASS: burst action ran at page build and rendered stats")
            except AssertionError as e:
                failures.append(f"initial bursts: {e}")

            # -- interactive control: slider -> re-run + update -----------
            t0 = loop.time()
            with user.client:
                for el in user.find(ui.slider).elements:
                    el.value = 0.02
            try:
                await user.should_see("ISI 0.020s")
                print(f"PASS: slider change re-ran the analysis action and "
                      f"updated the view ({loop.time() - t0:.2f}s)")
            except AssertionError as e:
                failures.append(f"slider rerun: {e}")

            # -- algorithm switch -> different detector runs -------------
            t0 = loop.time()
            with user.client:
                for el in user.find(ui.select).elements:
                    if "kapucu" in str(getattr(el, "options", "")):
                        el.value = "kapucu (CMA)"
            try:
                await user.should_see("kapucu (CMA), ISI 0.020s")
                print(f"PASS: algorithm switch re-ran a different analysis "
                      f"action ({loop.time() - t0:.2f}s)")
            except AssertionError as e:
                failures.append(f"select rerun: {e}")

            # -- long computation with progress + log streaming ----------
            t0 = loop.time()
            buttons = user.find("Run pipeline")
            buttons.click()  # not awaitable in this version; runs as background task
            try:
                await user.should_see("load Japan RAW 30s slice", retries=50)
                await user.should_see("cheby2 50 Hz high-pass filter",
                                     retries=300)
                await user.should_see("threshold crossing detection",
                                     retries=300)
                await user.should_see("worker finished", retries=600)
                dt = loop.time() - t0
                print(f"PASS: long pipeline ran with streamed progress "
                      f"({dt:.1f}s)")
            except AssertionError as e:
                failures.append(f"pipeline: {e}")

    print()
    if failures:
        print("FAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
