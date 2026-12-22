"""Application pixels never silently become desktop pixels; deadlines are bounded."""
import os
import ctypes
from ctypes import wintypes
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch, MagicMock

from PIL import Image
from screen_engine import ScreenCaptureUnavailable, ScreenEngine
from window_capture import (HEADER, MAGIC, capture_application, validate_target, _enable_physical_pixels,
                            _native_capture, _covered_by_displays, _physical_thread,
                            _VisibleWindowQuery, capture_visible_application, physical_capture_scope)


class ApplicationCaptureTests(unittest.TestCase):
    def test_physical_pixel_awareness_precedes_window_geometry_and_capture(self):
        user, gdi = MagicMock(), MagicMock()
        order = []
        user.IsWindow.side_effect = lambda *args: order.append("window") or False
        with patch("window_capture.ctypes.WinDLL", side_effect=[user, gdi], create=True), \
             patch("window_capture._enable_physical_pixels", side_effect=lambda *args: order.append("dpi")):
            with self.assertRaisesRegex(RuntimeError, "has closed"):
                _native_capture(12, 34)
        self.assertEqual(["dpi", "window"], order)

    def test_physical_pixel_awareness_uses_per_monitor_context_with_legacy_fallback(self):
        user = MagicMock()
        user.SetProcessDpiAwarenessContext.return_value = True
        _enable_physical_pixels(user)
        user.SetProcessDPIAware.assert_not_called()
        self.assertEqual(-4 & ((1 << (8 * __import__('ctypes').sizeof(__import__('ctypes').c_void_p))) - 1),
                         user.SetProcessDpiAwarenessContext.call_args.args[0].value)
        user.SetProcessDpiAwarenessContext.return_value = False
        _enable_physical_pixels(user)
        user.SetProcessDPIAware.assert_called_once()

    def test_handle_validation_rejects_bool_reuse_metadata_and_mixed_sources(self):
        self.assertEqual(dict(window=12, process=45), ScreenEngine.validate_region(dict(window=12, process=45)))
        for value in [dict(window=True, process=45), dict(window=12, process=False),
                      dict(window=0, process=45), dict(window=12, process=0),
                      dict(window=12, process=45, monitor="primary"), dict(window=12),
                      dict(window="12", process=45), dict(window=2**64, process=45)]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                ScreenEngine.validate_region(value)

    @unittest.skipUnless(os.name == "nt", "Windows application capture")
    def test_pixels_have_target_coordinates_and_no_desktop_fallback(self):
        import tempfile
        target = dict(window=12, process=45)
        data = HEADER.pack(MAGIC, -600, 70, 6, 5) + bytes([20, 30, 40, 0] * 29 + [80, 90, 100, 0])
        with patch("window_capture.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=data)) as run, \
             tempfile.TemporaryDirectory() as root:
            engine = ScreenEngine(Path(root))
            frame = engine._capture(target, [123])
        self.assertEqual((12, 10), frame.size)
        self.assertEqual((-600, 70, .5, .5), frame.info["desktop_map"])
        original, left, top = frame.info["glyph_source"]
        self.assertEqual((-600, 70), (left, top))
        self.assertEqual((40, 30, 20), original.getpixel((0, 0)))
        self.assertEqual((100, 90, 80), original.getpixel((5, 4)))
        self.assertEqual(2.0, run.call_args.kwargs["timeout"])
        self.assertIn("-I", run.call_args.args[0])

    @unittest.skipUnless(os.name == "nt", "Windows application capture")
    def test_timeout_and_blank_frames_are_actionable_not_desktop_capture(self):
        target = dict(window=12, process=45)
        with patch("window_capture.subprocess.run", side_effect=subprocess.TimeoutExpired([], 2)):
            with self.assertRaisesRegex(RuntimeError, "did not provide a frame"):
                capture_application(target)
        blank = HEADER.pack(MAGIC, 0, 0, 5, 5) + bytes(5 * 5 * 4)
        with patch("window_capture.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=blank)):
            with self.assertRaisesRegex(RuntimeError, "blank frame"):
                capture_application(target)

    @unittest.skipUnless(os.name == "nt", "Windows application capture")
    def test_closed_and_malformed_frames_are_rejected(self):
        for result, message in [(SimpleNamespace(returncode=1, stderr=b"Restore its window"), "Restore its window"),
                                (SimpleNamespace(returncode=0, stdout=b"partial"), "incomplete frame"),
                                (SimpleNamespace(returncode=0, stdout=HEADER.pack(MAGIC, 0, 0, 30000, 30000)), "invalid frame")]:
            with self.subTest(message=message), patch("window_capture.subprocess.run", return_value=result), self.assertRaisesRegex(RuntimeError, message):
                capture_application(dict(window=12, process=45))

    def test_preview_is_bounded_in_memory_and_preserves_source_dimensions(self):
        import base64
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            engine = ScreenEngine(Path(root))
            image = Image.new("L", (4000, 2000))
            with patch.object(engine, "_capture", return_value=image):
                preview = engine.preview(dict(window=12, process=45))
        self.assertEqual((4000, 2000, "application"), (preview["width"], preview["height"], preview["source"]))
        with Image.open(io.BytesIO(base64.b64decode(preview["image"]))) as small:
            self.assertEqual((960, 480), small.size)

    def test_preview_diagnoses_the_exact_sample_without_turning_raw_text_into_captions(self):
        import tempfile
        from screen_geometry import LocatedText
        with tempfile.TemporaryDirectory() as root:
            engine = ScreenEngine(Path(root))
            frame = Image.new("L", (600, 160), 255)
            frame.info["capture_info"] = dict(source="display", width=600, height=160, masked_percent=0)
            rejected = LocatedText("")
            rejected.raw_ocr = "Home / invented characters"
            with patch.object(engine, "_capture", return_value=frame), patch.object(engine, "recognize", return_value=rejected) as read:
                preview = engine.preview(dict(left=0, top=0, width=600, height=160), language="jpn", source="ja")
            self.assertIs(frame, read.call_args.kwargs["_frame"])
            self.assertEqual("Home / invented characters", preview["diagnostics"]["raw_ocr"])
            self.assertEqual("", preview["diagnostics"]["accepted_ocr"])
            self.assertNotIn("text", preview)

    def test_missing_ocr_files_preserve_preview_with_a_separate_error(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            engine = ScreenEngine(Path(root))
            frame = Image.new("L", (60, 16), 255)
            with patch.object(engine, "_capture", return_value=frame), patch.object(engine, "recognize", side_effect=ValueError("Missing OCR model")):
                preview = engine.preview(dict(left=0, top=0, width=60, height=16), language="jpn", source="ja")
            self.assertTrue(preview["image"])
            self.assertEqual("Missing OCR model", preview["diagnostics"]["recognition_error"])


class VisibleApplicationTests(unittest.TestCase):
    def test_physical_capture_scope_is_noop_outside_windows(self):
        with patch("window_capture.os.name", "posix"), \
             patch("window_capture.ctypes.WinDLL", create=True) as loader:
            with physical_capture_scope():
                pass
        loader.assert_not_called()

    def test_nested_physical_scopes_restore_outer_then_original_context(self):
        state = dict(thread=111)
        user = MagicMock()
        def awareness(value):
            previous = state["thread"]
            state["thread"] = value.value
            return previous
        user.SetThreadDpiAwarenessContext.side_effect = awareness
        physical = ctypes.c_void_p(-4).value
        with patch("window_capture.os.name", "nt"), \
             patch("window_capture.ctypes.WinDLL", return_value=user, create=True):
            with physical_capture_scope():
                self.assertEqual(physical, state["thread"])
                with _physical_thread(user):
                    self.assertEqual(physical, state["thread"])
                self.assertEqual(physical, state["thread"])
            self.assertEqual(111, state["thread"])
        self.assertEqual(4, user.SetThreadDpiAwarenessContext.call_count)
        user.SetProcessDpiAwarenessContext.assert_not_called()
        user.SetProcessDPIAware.assert_not_called()

    def test_visible_mode_is_explicit_not_a_false_or_truthy_fallback(self):
        self.assertEqual(dict(window=12, process=45, visible=True),
                         validate_target(dict(window=12, process=45, visible=True)))
        for value in (False, 0, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_target(dict(window=12, process=45, visible=value))
        with self.assertRaises(ValueError):
            capture_visible_application(dict(window=12, process=45))

    def test_monitor_union_supports_negative_origins_and_real_seams(self):
        monitors = [dict(left=-1920, top=0, width=1920, height=1080),
                    dict(left=0, top=-200, width=2560, height=1440)]
        self.assertTrue(_covered_by_displays(dict(left=-500, top=30, width=1000, height=800), monitors))
        self.assertFalse(_covered_by_displays(dict(left=-500, top=-100, width=1000, height=800), monitors))
        self.assertFalse(_covered_by_displays(dict(left=-2000, top=30, width=1000, height=800), monitors))

    def test_virtual_desktop_gaps_and_duplicate_monitor_overlap_are_not_coverage(self):
        area = dict(left=0, top=0, width=100, height=100)
        self.assertFalse(_covered_by_displays(area, [dict(left=0, top=0, width=40, height=100),
                                                   dict(left=60, top=0, width=40, height=100)]))
        self.assertFalse(_covered_by_displays(area, [dict(left=0, top=0, width=60, height=100)] * 2))
        self.assertTrue(_covered_by_displays(area, [area, area]))

    def test_dpi_thread_context_restores_after_success_and_capture_error(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                user = MagicMock()
                user.SetThreadDpiAwarenessContext.side_effect = [1234, 5678]
                try:
                    with _physical_thread(user):
                        if fail:
                            raise ValueError("Synthetic frame failure")
                except ValueError:
                    pass
                calls = user.SetThreadDpiAwarenessContext.call_args_list
                self.assertEqual(2, len(calls))
                self.assertEqual(1234, calls[-1].args[0].value)

    def test_dpi_context_failure_is_not_silently_virtualized(self):
        user = MagicMock()
        user.SetThreadDpiAwarenessContext.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "physical application coordinates"):
            with _physical_thread(user):
                self.fail("A failed scaling context must not enter capture")
        user.SetThreadDpiAwarenessContext.side_effect = [1234, 0]
        with self.assertRaisesRegex(RuntimeError, "restore"):
            with _physical_thread(user):
                pass

    def sample(self, snapshots=None, obstruction=None, monitors=None, grab_error=None):
        query = MagicMock()
        before = dict(left=-3, top=7, width=6, height=5)
        query.snapshot.side_effect = snapshots or [before, dict(before)]
        if obstruction is not None:
            query.unobscured.side_effect = obstruction
        shot = SimpleNamespace(size=(6, 5), rgb=bytes([20, 30, 40] * 30))
        capture = MagicMock()
        capture.monitors = monitors or [dict(left=-100, top=0, width=200, height=80),
                                        dict(left=-100, top=0, width=100, height=80),
                                        dict(left=0, top=0, width=100, height=80)]
        capture.grab.return_value = shot
        if grab_error is not None:
            capture.grab.side_effect = grab_error
        return query, capture

    def run_sample(self, query, capture):
        with patch("window_capture.os.name", "nt"), \
             patch("window_capture._VisibleWindowQuery", return_value=query), \
             patch("window_capture._physical_thread", return_value=nullcontext()), \
             patch("mss.mss") as factory:
            factory.return_value.__enter__.return_value = capture
            return capture_application(dict(window=12, process=45, visible=True))

    def test_explicit_visible_pixels_follow_exact_client_bounds_without_printwindow(self):
        query, capture = self.sample()
        with patch("window_capture.subprocess.run") as helper:
            image, bounds = self.run_sample(query, capture)
        helper.assert_not_called()
        self.assertEqual((6, 5), image.size)
        self.assertEqual((20, 30, 40), image.getpixel((0, 0)))
        self.assertEqual(dict(left=-3, top=7, width=6, height=5), bounds)
        capture.grab.assert_called_once_with(bounds)
        self.assertEqual(2, query.snapshot.call_count)
        self.assertEqual(2, query.unobscured.call_count)

    def test_covered_source_is_rejected_before_any_screen_pixels_are_read(self):
        query, capture = self.sample(obstruction=RuntimeError("covered by another window"))
        with self.assertRaisesRegex(RuntimeError, "covered"):
            self.run_sample(query, capture)
        capture.grab.assert_not_called()

    def test_source_occluded_or_closed_during_sample_discards_frame(self):
        for failure in ("covered", "closed"):
            with self.subTest(failure=failure):
                if failure == "covered":
                    query, capture = self.sample(obstruction=[None, RuntimeError("covered")])
                else:
                    query, capture = self.sample(snapshots=[dict(left=-3, top=7, width=6, height=5), RuntimeError("closed")])
                with self.assertRaisesRegex(RuntimeError, failure):
                    self.run_sample(query, capture)
                capture.grab.assert_called_once()

    def test_move_or_resize_during_sample_is_not_a_stale_overlay_coordinate(self):
        for after in (dict(left=-2, top=7, width=6, height=5), dict(left=-3, top=7, width=6, height=6)):
            with self.subTest(after=after):
                query, capture = self.sample(snapshots=[dict(left=-3, top=7, width=6, height=5), after])
                with self.assertRaisesRegex(RuntimeError, "moved or resized"):
                    self.run_sample(query, capture)

    def test_virtual_monitor_bounds_do_not_authorize_gap_pixels(self):
        monitors = [dict(left=-100, top=0, width=200, height=80),
                    dict(left=-100, top=0, width=95, height=80),
                    dict(left=5, top=0, width=95, height=80)]
        query, capture = self.sample(monitors=monitors)
        with self.assertRaisesRegex(RuntimeError, "outside the displays"):
            self.run_sample(query, capture)
        capture.grab.assert_not_called()

    def test_capture_failure_and_wrong_pixel_dimensions_are_errors(self):
        from mss.exception import ScreenShotError
        query, capture = self.sample(grab_error=ScreenShotError("Synthetic desktop unavailable"))
        with self.assertRaisesRegex(RuntimeError, "temporarily unavailable"):
            self.run_sample(query, capture)
        query, capture = self.sample()
        capture.grab.return_value.size = (7, 5)
        with self.assertRaisesRegex(RuntimeError, "invalid visible frame"):
            self.run_sample(query, capture)
        query, capture = self.sample()
        capture.grab.return_value.rgb = b"partial"
        with self.assertRaisesRegex(RuntimeError, "invalid visible frame"):
            self.run_sample(query, capture)

    def test_blank_visible_client_is_a_real_no_text_sample_not_printwindow_failure(self):
        query, capture = self.sample()
        capture.grab.return_value.rgb = bytes([255] * 6 * 5 * 3)
        image, _ = self.run_sample(query, capture)
        self.assertEqual(((255, 255),) * 3, image.getextrema())

    def test_monitor_layout_is_read_fresh_after_sampling_and_changes_discard_pixels(self):
        query, capture = self.sample()
        verification = MagicMock()
        verification.monitors = [dict(left=-100, top=0, width=300, height=80),
                                 dict(left=-100, top=0, width=100, height=80),
                                 dict(left=0, top=0, width=200, height=80)]
        first, second = MagicMock(), MagicMock()
        first.__enter__.return_value = capture
        second.__enter__.return_value = verification
        with patch("window_capture.os.name", "nt"), \
             patch("window_capture._VisibleWindowQuery", return_value=query), \
             patch("window_capture._physical_thread", return_value=nullcontext()), \
             patch("mss.mss", side_effect=[first, second]) as factory, \
             self.assertRaisesRegex(RuntimeError, "display layout changed"):
            capture_visible_application(dict(window=12, process=45, visible=True))
        self.assertEqual(2, factory.call_count)
        capture.grab.assert_called_once()
        verification.grab.assert_not_called()

    @staticmethod
    def native_query():
        user, dwm = MagicMock(), MagicMock()
        user.IsWindow.return_value = True
        user.IsWindowVisible.return_value = True
        user.IsIconic.return_value = False
        user.GetAncestor.return_value = 12
        def pid(handle, value): value._obj.value = 45; return 1
        def rectangle(handle, value):
            value._obj.left, value._obj.top, value._obj.right, value._obj.bottom = 0, 0, 120, 80
            return 1
        def origin(handle, value): value._obj.x, value._obj.y = -120, 40; return 1
        user.GetWindowThreadProcessId.side_effect = pid
        user.GetClientRect.side_effect = rectangle
        user.ClientToScreen.side_effect = origin
        user.GetWindowDisplayAffinity.return_value = False
        user.GetLayeredWindowAttributes.return_value = False
        dwm.DwmGetWindowAttribute.return_value = 0
        with patch("window_capture.ctypes.WinDLL", side_effect=[user, dwm], create=True):
            query = _VisibleWindowQuery()
        return query, user, dwm

    def test_native_client_geometry_is_physical_and_never_changes_foreground(self):
        query, user, _ = self.native_query()
        self.assertEqual(dict(left=-120, top=40, width=120, height=80), query.snapshot(dict(window=12, process=45)))
        user.SetForegroundWindow.assert_not_called()
        user.ShowWindow.assert_not_called()
        user.SetWindowPos.assert_not_called()

    def test_minimized_reused_child_or_protected_targets_fail_closed(self):
        for failure in ("minimized", "closed", "top-level", "protects", "not visible", "cloaked"):
            with self.subTest(failure=failure):
                query, user, dwm = self.native_query()
                if failure == "minimized": user.IsIconic.return_value = True
                if failure == "closed": user.GetWindowThreadProcessId.side_effect = lambda handle, value: 0
                if failure == "top-level": user.GetAncestor.return_value = 99
                if failure == "not visible": user.IsWindowVisible.return_value = False
                if failure == "protects":
                    def affinity(handle, value): value._obj.value = 17; return 1
                    user.GetWindowDisplayAffinity.side_effect = affinity
                if failure == "cloaked":
                    def cloak(handle, kind, value, size): value._obj.value = 1; return 0
                    dwm.DwmGetWindowAttribute.side_effect = cloak
                with self.assertRaisesRegex(RuntimeError, "not visible" if failure == "cloaked" else failure):
                    query.snapshot(dict(window=12, process=45))

    def test_any_visible_overlapping_window_is_blocking_even_without_a_title(self):
        query, user, _ = self.native_query()
        user.GetTopWindow.return_value = 30
        user.GetWindow.return_value = 12
        def rectangle(handle, value):
            value._obj.left, value._obj.top, value._obj.right, value._obj.bottom = 10, 10, 20, 20
            return 1
        user.GetWindowRect.side_effect = rectangle
        with self.assertRaisesRegex(RuntimeError, "covered by another window"):
            query.unobscured(dict(window=12, process=45), dict(left=0, top=0, width=100, height=100))

    def test_only_proven_zero_alpha_or_cloaked_overlays_can_be_skipped(self):
        for state in ("zero", "cloaked", "partial"):
            with self.subTest(state=state):
                query, user, dwm = self.native_query()
                user.GetTopWindow.return_value = 30
                user.GetWindow.return_value = 12
                def rectangle(handle, value):
                    value._obj.left, value._obj.top, value._obj.right, value._obj.bottom = 10, 10, 20, 20
                    return 1
                user.GetWindowRect.side_effect = rectangle
                if state == "cloaked":
                    def cloak(handle, kind, value, size): value._obj.value = 1; return 0
                    dwm.DwmGetWindowAttribute.side_effect = cloak
                else:
                    def alpha(handle, key, value, flags):
                        value._obj.value = 0 if state == "zero" else 1
                        flags._obj.value = 2
                        return 1
                    user.GetLayeredWindowAttributes.side_effect = alpha
                if state == "partial":
                    with self.assertRaisesRegex(RuntimeError, "covered"):
                        query.unobscured(dict(window=12, process=45), dict(left=0, top=0, width=100, height=100))
                else:
                    query.unobscured(dict(window=12, process=45), dict(left=0, top=0, width=100, height=100))

    def test_unknown_stacking_or_a_cycle_cannot_authorize_pixels(self):
        for next_window in (0, 30):
            query, user, _ = self.native_query()
            user.GetTopWindow.return_value = 30
            user.GetWindow.return_value = next_window
            user.IsWindowVisible.return_value = False
            with self.assertRaisesRegex(RuntimeError, "stacking order changed"):
                query.unobscured(dict(window=12, process=45), dict(left=0, top=0, width=100, height=100))


if __name__ == "__main__":
    unittest.main()
