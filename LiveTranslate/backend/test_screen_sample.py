"""Use synthetic frames to check source overlays never replace input to OCR."""
import sys
import unittest
import ctypes
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from screen_engine import ScreenCaptureUnavailable, ScreenEngine


class ScreenSampleTests(unittest.TestCase):
    def test_display_sample_after_visible_sample_reasserts_physical_thread_context(self):
        from PIL import Image
        physical = ctypes.c_void_p(-4).value
        unaware, per_monitor = 111, 222
        state = dict(thread=unaware, process=unaware, fail=False)
        user = MagicMock()
        def awareness(value):
            previous = state["thread"]
            state["thread"] = value.value
            return previous
        user.SetThreadDpiAwarenessContext.side_effect = awareness
        bounds = dict(left=-190, top=20, width=60, height=16)
        primary = dict(left=0, top=0, width=100, height=80, is_primary=True)
        operations = []
        def require_physical(operation):
            self.assertEqual(physical, state["thread"], operation + " used virtualized coordinates")
            operations.append(operation)
        query = MagicMock(user=user)
        def snapshot(target):
            require_physical("client bounds")
            return dict(bounds)
        query.snapshot.side_effect = snapshot
        query.unobscured.side_effect = lambda *args: require_physical("window stacking")
        test = self
        class FakeMss:
            def __init__(self):
                # Model MSS's real process-default side effect without any
                # native call. It cannot repair an explicit thread override.
                state["process"] = per_monitor
                require_physical("MSS construction")
            def __enter__(self): return self
            def __exit__(self, *args): return False
            @property
            def monitors(self):
                require_physical("monitor geometry")
                return [dict(left=-200, top=0, width=300, height=80),
                        dict(left=-200, top=0, width=200, height=80), primary]
            def grab(self, rect):
                require_physical("pixel sample")
                test.assertIn(rect, [bounds, {key: primary[key] for key in ("left", "top", "width", "height")}])
                if state["fail"]:
                    raise OSError("synthetic sample failure")
                image = Image.new("RGB", (rect["width"], rect["height"]), (12, 34, 56))
                return SimpleNamespace(size=image.size, rgb=image.tobytes())
        def exchange(*args):
            operations.append("capture lease")
            return True
        def visible_bounds(*args, **kwargs):
            require_physical("overlay bounds")
            return []
        with patch("window_capture.os.name", "nt"), \
             patch("window_capture.ctypes.WinDLL", return_value=user, create=True), \
             patch("window_capture._VisibleWindowQuery", return_value=query), \
             patch.dict(sys.modules, {"mss": SimpleNamespace(mss=FakeMss),
                                      "mss.exception": SimpleNamespace(ScreenShotError=OSError)}), \
             patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch.object(ScreenEngine, "_visible_bounds", side_effect=visible_bounds):
            visible = ScreenEngine._capture(dict(window=20, process=30, visible=True), [10])
            self.assertEqual(bounds, visible.info["capture_info"]["capture_bounds"])
            self.assertEqual((unaware, per_monitor), (state["thread"], state["process"]))
            display = ScreenEngine._capture(bounds, [10])
            self.assertEqual(bounds, display.info["capture_info"]["capture_bounds"])
            self.assertEqual(unaware, state["thread"])
            state["fail"] = True
            with self.assertRaises(ScreenCaptureUnavailable):
                ScreenEngine._capture(bounds, [10])
            self.assertEqual(unaware, state["thread"])
            state["fail"] = False
            display = ScreenEngine._capture({"monitor": "primary"}, [10])
            self.assertEqual({key: primary[key] for key in ("left", "top", "width", "height")},
                             display.info["capture_info"]["capture_bounds"])
            self.assertEqual(unaware, state["thread"])
        self.assertIn("overlay bounds", operations)
        self.assertIn("monitor geometry", operations)
        user.SetProcessDpiAwarenessContext.assert_not_called()
        user.SetProcessDPIAware.assert_not_called()

    def test_visible_application_hides_own_windows_and_preserves_physical_geometry(self):
        from PIL import Image
        from screen_geometry import physical_box
        pixels = Image.new("RGB", (60, 16), (20, 27, 37))
        target = dict(window=20, process=30, visible=True)
        bounds = dict(left=-918, top=42, width=60, height=16)
        calls = []
        def exchange(message, token):
            calls.append(message)
            return True
        def sample(region):
            self.assertEqual(target, region)
            self.assertEqual(0x8244 if len(calls) == 1 else 0x8245, calls[-1])
            return pixels, bounds
        with patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch("window_capture.capture_application", side_effect=sample):
            frame = ScreenEngine._capture(target, [10])
            self.assertEqual(bounds, frame.info["capture_info"]["capture_bounds"])
            self.assertEqual("visible application", frame.info["capture_info"]["source"])
            self.assertEqual((-918, 42, -858, 58), physical_box(frame, (0, 0, *frame.size)))
            with ScreenEngine.manual_capture():
                ScreenEngine._capture(target, [10])
        self.assertEqual([0x8244, 0x8242, 0x8245, 0x8242], calls)

    def test_visible_application_without_coordinator_never_samples(self):
        with patch.object(ScreenEngine, "_sample_messages", return_value=None), \
             patch("window_capture.capture_application") as capture:
            with self.assertRaisesRegex(ScreenCaptureUnavailable, "dashboard"):
                ScreenEngine._capture(dict(window=20, process=30, visible=True), [10])
        capture.assert_not_called()

    def test_expired_visible_lease_discards_application_frame(self):
        from PIL import Image
        exchange = MagicMock(side_effect=[True, False])
        with patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch("window_capture.capture_application", return_value=(Image.new("RGB", (60, 16)),
                   dict(left=5, top=7, width=60, height=16))):
            with self.assertRaisesRegex(ScreenCaptureUnavailable, "display changed"):
                ScreenEngine._capture(dict(window=20, process=30, visible=True), [10])

    def test_background_application_does_not_hide_dashboard_or_fall_back(self):
        from PIL import Image
        bounds = dict(left=-918, top=42, width=60, height=16)
        with patch.object(ScreenEngine, "_sample_messages", side_effect=AssertionError("No visible sampling")), \
             patch("window_capture.capture_application", return_value=(Image.new("RGB", (60, 16)), bounds)):
            frame = ScreenEngine._capture(dict(window=20, process=30), [10])
        self.assertEqual(bounds, frame.info["capture_info"]["capture_bounds"])
        self.assertEqual("application", frame.info["capture_info"]["source"])

    def test_preview_reports_actual_bounds_without_resampling(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        original = Image.new("RGB", (60, 16), (20, 27, 37))
        frame = original.resize((120, 32))
        bounds = dict(left=-918, top=42, width=60, height=16)
        frame.info.update(glyph_source=(original, -918, 42), capture_info=dict(capture_bounds=bounds))
        with tempfile.TemporaryDirectory() as directory:
            engine = ScreenEngine(Path(directory))
            with patch.object(engine, "_capture", return_value=frame) as capture:
                result = engine.preview(dict(window=20, process=30, visible=True), [10])
        capture.assert_called_once()
        self.assertEqual(bounds, result["capture_bounds"])
        self.assertEqual("visible application", result["source"])
        self.assertEqual(bounds, result["diagnostics"]["capture_bounds"])
        self.assertEqual((60, 16), (result["width"], result["height"]))

    def test_manual_mode_uses_a_separate_bounded_lease_and_restores_intent(self):
        calls = []
        def exchange(message, token):
            calls.append(message)
            return True
        fake = MagicMock()
        capture = fake.mss.return_value.__enter__.return_value
        from PIL import Image
        pixels = Image.new("RGB", (60, 16), (20, 27, 37))
        capture.grab.return_value = SimpleNamespace(size=pixels.size, rgb=pixels.tobytes())
        rect = dict(left=0, top=0, width=60, height=16)
        with patch.dict(sys.modules, {"mss": fake, "mss.exception": SimpleNamespace(ScreenShotError=OSError)}), \
             patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch.object(ScreenEngine, "_visible_bounds", return_value=[]):
            with self.assertRaisesRegex(ValueError, "cancelled"):
                with ScreenEngine.manual_capture():
                    ScreenEngine._capture(rect, [10])
                    raise ValueError("cancelled")
            ScreenEngine._capture(rect, [10])
        self.assertEqual([0x8243, 0x8242, 0x8241, 0x8242], calls)

    def test_coverage_counts_clipped_overlapping_windows_only_once(self):
        rect = dict(left=10, top=20, width=100, height=50)
        self.assertEqual(50, ScreenEngine._masked_percent(rect, [(0, 0, 60, 100), (10, 20, 60, 70)]))
        self.assertEqual(100, ScreenEngine._masked_percent(rect, [(0, 0, 60, 100), (60, 20, 200, 70)]))
        self.assertEqual(0, ScreenEngine._masked_percent(rect, [(200, 200, 250, 250)]))

    def test_fully_covered_watch_does_not_run_blank_capture_or_ocr(self):
        fake = MagicMock()
        capture = fake.mss.return_value.__enter__.return_value
        exchange = MagicMock(return_value=True)
        with patch.dict(sys.modules, {"mss": fake, "mss.exception": SimpleNamespace(ScreenShotError=OSError)}), \
             patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch.object(ScreenEngine, "_visible_bounds", return_value=[(0, 0, 100, 100)]):
            with self.assertRaisesRegex(ScreenCaptureUnavailable, "covered by a LiveTranslate"):
                ScreenEngine._capture(dict(left=0, top=0, width=50, height=30), [10])
        capture.grab.assert_not_called()
        self.assertEqual([0x8241, 0x8242], [call.args[0] for call in exchange.call_args_list])

    def test_end_matching_lease_on_success_and_capture_failure(self):
        calls = []
        def exchange(message, token):
            calls.append((message, token))
            return True
        with patch.object(ScreenEngine, "_sample_messages", return_value=exchange):
            with ScreenEngine._sample_lease([10]) as held:
                self.assertTrue(held)
            with self.assertRaisesRegex(OSError, "grab failed"):
                with ScreenEngine._sample_lease([10]):
                    raise OSError("grab failed")
        self.assertEqual([0x8241, 0x8242, 0x8241, 0x8242], [m for m, _ in calls])
        self.assertEqual(calls[0][1], calls[1][1])
        self.assertEqual(calls[2][1], calls[3][1])

    def test_failed_begin_never_grabs_and_attempts_cleanup(self):
        exchange = MagicMock(return_value=False)
        with patch.object(ScreenEngine, "_sample_messages", return_value=exchange):
            with self.assertRaises(ScreenCaptureUnavailable):
                with ScreenEngine._sample_lease([10]):
                    self.fail("An unacknowledged sample must not begin")
        self.assertEqual([0x8241, 0x8242], [call.args[0] for call in exchange.call_args_list])

    def test_expired_or_superseded_grab_discards_frame(self):
        exchange = MagicMock(side_effect=[True, False])
        with patch.object(ScreenEngine, "_sample_messages", return_value=exchange):
            with self.assertRaises(ScreenCaptureUnavailable):
                with ScreenEngine._sample_lease([10]) as held:
                    self.assertTrue(held)

    def test_legacy_capture_uses_normal_bounds(self):
        with patch.object(ScreenEngine, "_sample_messages", return_value=None):
            with ScreenEngine._sample_lease([10]) as held:
                self.assertFalse(held)

    def test_changes_under_direct_fallback_are_visible_and_caption_pixels_are_absent(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is needed for synthetic pixel verification")
        fake = MagicMock()
        capture = fake.mss.return_value.__enter__.return_value
        background = Image.new("RGB", (60, 16), (12, 34, 56))
        capture_box = dict(left=-918, top=42, width=60, height=16)
        sample_point = (12, 7)
        ink = (250, 253, 245)
        paused = False
        calls = []

        def exchange(message, token):
            nonlocal paused
            self.assertEqual(0x8241 if not paused else 0x8242, message)
            paused = not paused
            calls.append("hide" if paused else "restore")
            return True

        def bounds(handles, include_source_windows=True):
            self.assertFalse(include_source_windows)
            return [(-918, 42, -915, 44)]

        def grab(rect):
            self.assertEqual(capture_box, rect)
            image = background.copy()
            if not paused:
                image.putpixel(sample_point, ink)
            calls.append("grab")
            return SimpleNamespace(size=image.size, rgb=image.tobytes())

        capture.grab.side_effect = grab
        with patch.dict(sys.modules, {"mss":fake, "mss.exception":SimpleNamespace(ScreenShotError=OSError)}), \
             patch.object(ScreenEngine, "_sample_messages", return_value=exchange), \
             patch.object(ScreenEngine, "_visible_bounds", side_effect=bounds):
            for underlying in ((160, 32, 9), (29, 15, 235)):
                background.putpixel(sample_point, underlying)
                frame = ScreenEngine._capture(capture_box, [10, 11, 12])
                original, x, y = frame.info["glyph_source"]
                self.assertEqual((-918, 42), (x, y))
                self.assertEqual((120, 32), frame.size)
                self.assertEqual((60, 16), original.size)
                self.assertEqual(capture_box, frame.info["capture_info"]["capture_bounds"])
                self.assertEqual(underlying, original.getpixel(sample_point))
                self.assertEqual((255, 255, 255), original.getpixel((1, 1)))
                self.assertFalse(paused)
        self.assertEqual(["hide", "grab", "restore"] * 2, calls)


if __name__ == "__main__":
    unittest.main()
