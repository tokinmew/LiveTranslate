"""Screen request routing added in 0.8.4: profile propagation, Han-only language and region hints."""
from collections import OrderedDict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from screen_geometry import LocatedText
from worker import Worker, _ScreenRequest
from test_worker import FakeAudio, FakeScreen, FakeText


class RoutingText(FakeText):
    """Enough of the text engine to exercise language routing without models."""
    SIMPLIFIED = set("请开窗户见谢们帮气这")

    def __init__(self, root):
        super().__init__(root)
        self.codes = {"ja", "zh", "zt", "ko"}
        self.calls = []
        self.detected = []

    def translate(self, text, source):
        self.calls.append((source, text))
        return {"text": "English for " + text, "language": source}

    def _chinese_script(self, text):
        if any(char in self.SIMPLIFIED for char in text):
            return "zh"
        raise ValueError("shared characters")

    def caption_han_language(self, text):
        self.detected.append(text)
        return "zh"


class ScreenRoutingTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        for item in (patch("worker.TextEngine", RoutingText), patch("worker.AudioEngine", FakeAudio),
                     patch("worker.ScreenEngine", FakeScreen), patch.object(Worker, "_jobs", lambda self: None),
                     patch("worker.model_files_present", return_value=False)):
            item.start()
            self.addCleanup(item.stop)
        self.worker = Worker(Path(self.directory.name), self.events.append)
        self.addCleanup(self.worker.close)

    def request(self, **values):
        return _ScreenRequest(self.worker.screen_once_ticket, "s", 1, {"monitor": "primary"}, "auto", "jpn", "", 0.5,
                              "screen_once", available_sources=frozenset(("ja", "zh", "zt", "ko")), **values)

    def languages(self, segments, request):
        _, result = self.worker._translate_segments(tuple(segments), "auto", request)
        return [source for source, _ in self.worker.text.calls], result

    def test_one_shot_cjk_read_passes_the_selected_profile_like_watch_and_preview(self):
        seen = []
        def recognize(region, language, executable, **options):
            seen.append((language, options.get("source")))
            return ""
        self.worker.screen.codes = {"jpn"}
        with patch.object(self.worker.screen, "recognize", side_effect=recognize, create=True):
            self.worker.read_screen_once({"source": "ja", "region": {"left": 0, "top": 0, "width": 100, "height": 100}})
            self.worker.screen_once_thread.join(timeout=2)
        self.assertEqual([("jpn", "ja")], seen)

    def test_han_only_sign_follows_kana_in_the_same_frame(self):
        sign = ("han", "歌舞伎町一番街")
        calls, result = self.languages([sign, ("ja", "劇場通り")], self.request())
        self.assertEqual(["ja", "ja"], calls)
        self.assertEqual("ja", result["language"])
        self.assertEqual([], self.worker.text.detected, "context decided; the guessing detector was not needed")

    def test_without_context_the_previous_detector_still_decides(self):
        calls, result = self.languages([("han", "歌舞伎町一番街")], self.request())
        self.assertEqual(["zh"], calls)
        self.assertEqual(["歌舞伎町一番街"], self.worker.text.detected)

    def test_stated_preference_routes_unmarked_han_text(self):
        calls, _ = self.languages([("han", "歌舞伎町一番街")], self.request(han_default="ja"))
        self.assertEqual(["ja"], calls)
        self.assertEqual([], self.worker.text.detected)
        self.worker.text.calls.clear()
        calls, _ = self.languages([("han", "歌舞伎町一番街")], self.request(han_default="zt"))
        self.assertEqual(["zt"], calls)

    def test_simplified_only_characters_stay_chinese_despite_japanese_context_or_preference(self):
        calls, _ = self.languages([("han", "请打开窗户"), ("ja", "ありがとう")], self.request())
        self.assertEqual(["zh", "ja"], sorted(calls, reverse=True))
        self.worker.text.calls.clear()
        calls, _ = self.languages([("han", "请打开窗户")], self.request(han_default="ja"))
        self.assertEqual(["zh"], calls)

    def test_mixed_phonetic_scripts_prove_nothing_about_han_text(self):
        calls, _ = self.languages([("han", "再見"), ("ja", "またね"), ("ko", "안녕")], self.request())
        self.assertEqual(["再見"], self.worker.text.detected)

    def test_recent_kana_in_this_watch_carries_to_a_later_sign_then_expires(self):
        request = self.request()
        self.languages([("ja", "こんにちは")], request)
        self.worker.text.calls.clear()
        calls, _ = self.languages([("han", "歌舞伎町一番街")], request)
        self.assertEqual(["ja"], calls)
        request.han_seen = ("ja", request.han_seen[1] - self.worker.HAN_CONTEXT_SECONDS - 1)
        self.worker.text.calls.clear()
        calls, _ = self.languages([("han", "営業中")], request)
        self.assertEqual(["zh"], calls)
        # Korean on screen clears a remembered Japanese context.
        request = self.request()
        self.languages([("ja", "こんにちは")], request)
        self.languages([("ko", "안녕하세요")], request)
        self.worker.text.calls.clear()
        self.assertEqual(["zh"], self.languages([("han", "歌舞伎町一番街")], request)[0])

    def test_cached_wording_is_kept_per_routed_language(self):
        cache = OrderedDict()
        request = self.request()
        sign = ("han", "歌舞伎町一番街")
        self.worker._translate_segments((sign,), "auto", request, cache)
        self.worker._translate_segments((sign,), "auto", request, cache)
        self.assertEqual([("zh", "歌舞伎町一番街")], self.worker.text.calls, "unchanged routing reuses the cache")
        # Kana appears: the sign is translated again as Japanese, not served from the Chinese entry.
        self.worker._translate_segments((sign, ("ja", "劇場通り")), "auto", request, cache)
        self.assertIn(("ja", "歌舞伎町一番街"), self.worker.text.calls)

    def test_typed_text_never_uses_screen_context(self):
        self.worker._translate_segments((("han", "再見"), ("ja", "またね")), "auto")
        self.assertEqual(["再見"], self.worker.text.detected)

    def test_invalid_preference_is_rejected_before_any_capture(self):
        self.worker.screen.codes = {"jpn", "chi_sim", "chi_tra", "kor"}
        item = {"source": "auto", "han_default": "klingon", "region": {"left": 0, "top": 0, "width": 100, "height": 100}}
        with self.assertRaisesRegex(ValueError, "Han-only"):
            self.worker._screen_request(item, "screen_once")
        item["han_default"] = "ja"
        self.assertEqual("ja", self.worker._screen_request(item, "screen_once").han_default)

    def test_vertical_and_slanted_regions_carry_renderer_hints(self):
        column = (139, 730, 165, 814)
        row = (322, 449, 645, 506)
        original = LocatedText("劇場通り\n歌舞伎町一番街", [("劇場通り", [(0, 4, column)]), ("歌舞伎町一番街", [(0, 7, row)])])
        original.region_details = {column: {"vertical": True, "angle": 0.0}, row: {"vertical": False, "angle": 6.5}}
        _, result = self.worker.translate_screen_text(original, "ja")
        regions = {region["original"]: region for region in result["regions"]}
        self.assertTrue(regions["劇場通り"]["vertical"])
        self.assertNotIn("angle", regions["劇場通り"])
        self.assertEqual(6.5, regions["歌舞伎町一番街"]["angle"])
        self.assertNotIn("vertical", regions["歌舞伎町一番街"])

    def test_status_reports_the_reader_without_requiring_it(self):
        status = self.worker.asset_status()
        self.assertEqual({"installed": False, "enabled": False, "error": ""}, status["scene_reader"])
        self.worker.screen.scene_reader_status = lambda: {"installed": True, "enabled": True, "error": ""}
        self.assertTrue(self.worker.asset_status()["scene_reader"]["installed"])


if __name__ == "__main__":
    unittest.main()
