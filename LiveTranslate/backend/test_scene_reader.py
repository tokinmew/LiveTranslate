"""Detector-based reader: acceptance rules, geometry and engine integration.

Most checks use small fake ONNX sessions so they run without model files.
The final class reads real rendered text and runs only where the two checked
models are installed (set LIVETRANSLATE_SCENE_DATA to a data folder).
"""
import hashlib
import math
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import scene_reader
from scene_reader import Glyph, Line, SceneReader, acceptable, hangul_candidate, located_regions
from screen_engine import ScreenEngine, _touches_mask


def line(text, confidence, box=(100, 100, 100, 100), vertical=False, each=None):
    left, top = box[0], box[1]
    if box[2] <= left:
        box = (left, top, left + 30 * max(1, len(text)), top + 32)
    step = 1 / max(1, len(text))
    scores = each or [confidence] * len(text)
    glyphs = [Glyph(char, score, index * step, (index + 1) * step) for index, (char, score) in enumerate(zip(text, scores))]
    return Line(text, sum(scores) / max(1, len(scores)), box, (), 0.0, vertical, glyphs)


class AcceptanceTests(unittest.TestCase):
    def test_confident_sentences_and_signs_are_accepted(self):
        for text, score in (("こんにちは。今日はいい天気です。", 0.99), ("歌舞伎町一番街", 0.97), ("入口", 0.95), ("请打开窗户。", 0.9)):
            with self.subTest(text=text):
                self.assertTrue(acceptable(line(text, score)))

    def test_uncertain_guesses_are_rejected_by_length(self):
        self.assertFalse(acceptable(line("招你み烧本陣", 0.69)))      # blurred sign, long
        self.assertFalse(acceptable(line("烧肉", 0.84)))              # two glyphs need 0.90
        self.assertFalse(acceptable(line("東京駅前", 0.9, each=[0.99, 0.99, 0.99, 0.2])))  # one unreadable glyph

    def test_single_glyphs_need_near_certainty_and_are_never_icon_shapes(self):
        self.assertTrue(acceptable(line("駅", 0.99)))
        self.assertFalse(acceptable(line("駅", 0.91)))
        for icon in "口田白一日":
            with self.subTest(icon=icon):
                self.assertFalse(acceptable(line(icon, 0.999)))
        # A lone glyph inside a longer Latin row is an OCR slip, not a label.
        self.assertFalse(acceptable(line("Settings 駅 menu", 0.99)))
        self.assertFalse(acceptable(line("駅", 0.99, box=(0, 0, 9, 9))))

    def test_english_and_symbols_alone_are_never_foreign_text(self):
        for text in ("Home", "Was this page helpful?", "7F", "→ ≡ ○", ""):
            with self.subTest(text=text):
                self.assertFalse(acceptable(line(text, 1.0)))

    def test_only_unread_non_latin_lines_go_to_the_korean_recogniser(self):
        self.assertTrue(hangul_candidate(line("才是苣 望め 手州丑", 0.41, box=(0, 0, 300, 40))))
        self.assertFalse(hangul_candidate(line("Open the settings menu", 0.99, box=(0, 0, 300, 40))))
        self.assertFalse(hangul_candidate(line("Opon tho sottings", 0.7, each=[0.9] * 17, box=(0, 0, 300, 40))))
        self.assertFalse(hangul_candidate(line("才是苣", 0.4, box=(0, 0, 10, 10))))
        # On Hangul this model returns nothing, or one stray mark, for a whole row.
        self.assertTrue(hangul_candidate(line("", 0.0, box=(0, 0, 300, 40))))
        self.assertTrue(hangul_candidate(line(".", 0.9, box=(0, 0, 300, 40))))
        self.assertFalse(hangul_candidate(line("", 0.0, box=(0, 0, 40, 36))), "a lone icon-sized blob is not a row")

    def test_a_row_reported_twice_keeps_the_fuller_reading_and_combined_extent(self):
        from scene_reader import merge_overlaps
        first = line("今", 1.0, box=(120, 370, 165, 411))
        whole = line("今天天气很好", 0.98, box=(146, 365, 365, 417))
        other = line("营业中", 0.99, box=(146, 500, 300, 540))
        merged = merge_overlaps([first, whole, other])
        self.assertEqual({"今天天气很好", "营业中"}, {item.text for item in merged})
        self.assertEqual((120, 365, 365, 417), next(item.box for item in merged if item.text == "今天天气很好"))
        # Different text that merely sits nearby is never merged away.
        neighbour = line("出口", 0.99, box=(380, 365, 460, 417))
        self.assertEqual(2, len(merge_overlaps([whole, neighbour])))


class RegionTests(unittest.TestCase):
    def test_whole_foreign_line_maps_to_one_physical_box(self):
        regions, details = located_regions([line("歌舞伎町一番街", 1.0, box=(322, 449, 645, 506))], "ja", origin=(-1920, 40))
        self.assertEqual([("歌舞伎町一番街", [(0, 7, (-1598, 489, -1275, 546))])], regions)
        self.assertEqual({(-1598, 489, -1275, 546): {"vertical": False, "angle": 0.0}}, details)

    def test_foreign_phrase_sharing_a_row_with_english_gets_its_own_span(self):
        from screen_geometry import positioned_segments
        text = "Settings 設定を開く menu"
        regions, _ = located_regions([line(text, 0.99, box=(0, 0, 200, 30))], "auto")
        value, spans = regions[0]
        self.assertEqual(text, value)
        placed = list(positioned_segments(value, spans, "auto"))
        self.assertEqual(1, len(placed))
        key, box = placed[0]
        self.assertEqual(("ja", "設定を開く"), key)
        # Characters 9..13 of 19: the caption covers the phrase, not the row.
        self.assertEqual((math.floor(200 * 9 / 19), 0, math.ceil(200 * 14 / 19), 30), box)

    def test_two_sentences_in_one_row_are_placed_separately(self):
        from screen_geometry import positioned_segments
        text = "こんにちは。今日はいい天気です。"
        regions, _ = located_regions([line(text, 1.0, box=(234, 402, 1297, 485))], "ja")
        placed = list(positioned_segments(*regions[0], "ja"))
        self.assertEqual([("ja", "こんにちは。"), ("ja", "今日はいい天気です。")], [key for key, _ in placed])
        self.assertLess(placed[0][1][2], placed[1][1][2])
        self.assertEqual(1297, placed[1][1][2])

    def test_lines_without_supported_text_produce_no_region(self):
        self.assertEqual(([], {}), located_regions([line("Home", 1.0), line("안녕하세요", 0.9)], "ja"))

    def test_scale_maps_a_reduced_frame_to_physical_pixels(self):
        regions, _ = located_regions([line("入口", 0.99, box=(10, 20, 50, 40))], "auto", origin=(100, 200), scale=(2.0, 2.0))
        self.assertEqual((120, 240, 200, 280), regions[0][1][0][2])

    def test_vertical_span_runs_down_the_column(self):
        column = line("劇場通り", 0.99, box=(139, 730, 165, 814), vertical=True)
        self.assertEqual((139, 772, 165, 814), column.span_box(2, 4))
        _, details = located_regions([column], "ja")
        self.assertTrue(details[(139, 730, 165, 814)]["vertical"])


class FakeSession:
    """Stands in for onnxruntime: a fixed probability map or character sequence."""
    def __init__(self, output, characters=None):
        self.output = output
        self.calls = 0
        self.characters = characters

    def get_inputs(self):
        return [SimpleNamespace(name="x")]

    def get_modelmeta(self):
        return SimpleNamespace(custom_metadata_map={"character": "\n".join(self.characters or [])})

    def run(self, _, feed):
        self.calls += 1
        value = self.output(feed["x"]) if callable(self.output) else self.output
        return [value]


class PipelineTests(unittest.TestCase):
    def reader(self, det, rec, characters):
        sessions = {"det.onnx": FakeSession(det), "rec.onnx": FakeSession(rec, characters)}
        return SceneReader("unused", threads=1, session_factory=lambda path: sessions[Path(path).name]), sessions

    def test_detector_size_is_bounded_and_a_multiple_of_32(self):
        self.assertEqual((1920, 1088), SceneReader._detector_size(1920, 1080, 1920))
        self.assertEqual((1920, 1088), SceneReader._detector_size(3840, 2160, 1920))
        self.assertEqual((1024, 480), SceneReader._detector_size(1024, 480, 1920))
        # Tiny selections are enlarged so small text reaches the detector.
        width, height = SceneReader._detector_size(138, 34, 1920)
        self.assertEqual((416, 96), (width, height))
        self.assertEqual((0, 0), (width % 32, height % 32))

    def test_one_detected_area_is_read_once_and_cached_while_unchanged(self):
        import numpy as np
        from PIL import Image

        def det(batch):
            height, width = batch.shape[2:]
            probability = np.zeros((1, 1, height, width), np.float32)
            probability[0, 0, 40:60, 100:300] = 0.95
            return probability

        def rec(batch):
            # Time steps: blank 日 日 blank 本 blank 語 blank -> "日本語".
            output = np.zeros((batch.shape[0], 8, 5), np.float32)
            for step, token in enumerate((0, 1, 1, 0, 2, 0, 3, 0)):
                output[:, step, token] = 0.97
            return output

        reader, sessions = self.reader(det, rec, ["日", "本", "語"])
        image = Image.new("RGB", (640, 480), "white")
        lines = reader.read(image)
        self.assertEqual(["日本語"], [found.text for found in lines])
        found = lines[0]
        self.assertAlmostEqual(0.97, found.confidence, places=5)
        # The shrunken core is grown back by the detector's unclip ratio.
        self.assertLess(found.box[0], 100)
        self.assertGreater(found.box[2], 300)
        self.assertLess(found.box[1], 40)
        self.assertEqual([0.0, 1.0], [found.glyphs[0].start, found.glyphs[-1].end])
        self.assertFalse(found.vertical)
        self.assertEqual(1, sessions["rec.onnx"].calls)
        reader.read(image)
        self.assertEqual(1, sessions["rec.onnx"].calls, "an unchanged line must not be recognised again")
        self.assertEqual(2, sessions["det.onnx"].calls)

    def test_weak_or_empty_detections_yield_no_lines(self):
        import numpy as np
        from PIL import Image
        weak = lambda batch: np.full((1, 1, *batch.shape[2:]), 0.1, np.float32)
        reader, sessions = self.reader(weak, lambda batch: np.zeros((1, 4, 3), np.float32), ["日"])
        self.assertEqual([], reader.read(Image.new("RGB", (320, 320))))
        self.assertEqual(0, sessions["rec.onnx"].calls)

    def test_tall_areas_are_read_as_vertical_columns(self):
        import numpy as np
        from PIL import Image

        def det(batch):
            probability = np.zeros((1, 1, *batch.shape[2:]), np.float32)
            probability[0, 0, 100:400, 200:230] = 0.9
            return probability
        seen = []

        def rec(batch):
            seen.append(batch.shape)
            output = np.zeros((batch.shape[0], 6, 4), np.float32)
            for step, token in enumerate((1, 0, 2, 0, 3, 0)):
                output[:, step, token] = 0.9
            return output
        reader, _ = self.reader(det, rec, ["劇", "場", "通"])
        found = reader.read(Image.new("RGB", (640, 480), "white"))[0]
        self.assertTrue(found.vertical)
        self.assertEqual("劇場通", found.text)
        self.assertGreater(seen[0][3], seen[0][2], "the column is turned into a row for recognition")

    def test_slanted_text_reports_its_angle_and_long_axis(self):
        import numpy as np
        xs, ys = np.meshgrid(np.arange(0, 200, dtype=float), np.arange(0, 12, dtype=float))
        xs, ys = xs.ravel(), ys.ravel()
        angle = math.radians(15)
        rx = xs * math.cos(angle) - ys * math.sin(angle) + 50
        ry = xs * math.sin(angle) + ys * math.cos(angle) + 50
        quad = SceneReader._oriented_box(np, rx, ry)
        measured = math.degrees(math.atan2(quad[1][1] - quad[0][1], quad[1][0] - quad[0][0]))
        self.assertAlmostEqual(15, measured, delta=1.5)
        # A compact blob has no reliable direction and stays axis-aligned.
        square = SceneReader._oriented_box(np, *map(np.ravel, np.meshgrid(np.arange(20.0), np.arange(20.0))))
        self.assertAlmostEqual(square[0][1], square[1][1])

    def test_models_count_as_installed_only_with_their_pinned_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            payloads = {"det.onnx": b"reviewed detector", "rec.onnx": b"reviewed recogniser"}
            pinned = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in payloads.items()}
            with patch.object(scene_reader, "MODELS", pinned):
                self.assertFalse(scene_reader.installed(folder))
                target = Path(folder) / scene_reader.FOLDER
                target.mkdir()
                (target / "det.onnx").write_bytes(payloads["det.onnx"])
                self.assertFalse(scene_reader.installed(folder))
                (target / "rec.onnx").write_bytes(b"x" * len(payloads["rec.onnx"]))
                self.assertFalse(scene_reader.installed(folder), "same size, different bytes")
                os.utime(target / "rec.onnx", ns=(1, 1))
                (target / "rec.onnx").write_bytes(payloads["rec.onnx"])
                self.assertTrue(scene_reader.installed(folder))

    def test_model_disappearing_after_stat_is_not_installed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / scene_reader.FOLDER
            target.mkdir()
            model = target / "det.onnx"
            model.write_bytes(b"reviewed detector")
            pinned = {"det.onnx": (model.stat().st_size, hashlib.sha256(model.read_bytes()).hexdigest())}
            original_open = Path.open

            def disappear(path, *args, **kwargs):
                if path == model:
                    path.unlink()
                return original_open(path, *args, **kwargs)

            with patch.object(scene_reader, "MODELS", pinned), patch.object(Path, "open", disappear):
                self.assertFalse(scene_reader.installed(folder))
            self.assertFalse(model.exists())

    def test_unreadable_model_is_not_installed_and_can_recover(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / scene_reader.FOLDER
            target.mkdir()
            model = target / "det.onnx"
            payload = b"reviewed detector"
            model.write_bytes(payload)
            pinned = {"det.onnx": (len(payload), hashlib.sha256(payload).hexdigest())}
            with patch.object(scene_reader, "MODELS", pinned):
                with patch.object(Path, "open", side_effect=PermissionError("model is temporarily unreadable")):
                    self.assertFalse(scene_reader.installed(folder))
                self.assertTrue(scene_reader.installed(folder), "a failed read must not cache a negative identity")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.engine = ScreenEngine(Path(self.directory.name))
        for code in ("jpn", "kor", "chi_sim", "chi_tra"):
            (self.engine.root / (code + ".traineddata")).write_bytes(b"x" * 2000)
        self.region = dict(left=-1920, top=0, width=800, height=400, full_display=True)

    def frame(self, colour=255, masked=()):
        from PIL import Image
        original = Image.new("RGB", (800, 400), (colour,) * 3)
        gray = original.convert("L")
        gray.info["desktop_map"] = (-1920, 0, 1.0, 1.0)
        gray.info["glyph_source"] = (original, -1920, 0)
        gray.info["capture_info"] = {"source": "display", "masked_percent": 0}
        if masked:
            gray.info["masked_bounds"] = list(masked)
        return gray

    def read(self, lines, frame=None, source="ja", language="jpn", **patches):
        native = SimpleNamespace(PyTessBaseAPI=MagicMock(side_effect=AssertionError("classic reader must stay idle")))
        fake = SimpleNamespace(read=MagicMock(return_value=lines))
        self.engine._scene = fake
        with patch("scene_reader.installed", return_value=True), \
             patch.object(self.engine, "_native_engine", return_value=patches.get("native", native)), \
             patch.object(self.engine, "_capture", return_value=frame or self.frame()), \
             patch.object(self.engine.english_guard, "detect", side_effect=AssertionError("no English helper needed")):
            return self.engine.recognize_watched(self.region, language, "", source, ()), fake

    def test_installed_reader_replaces_the_classic_path_and_maps_to_the_desktop(self):
        result, fake = self.read([line("歌舞伎町一番街", 1.0, box=(322, 149, 645, 206)), line("Home", 1.0), line("白", 0.91)])
        self.assertEqual("歌舞伎町一番街", str(result))
        self.assertEqual((("歌舞伎町一番街", [(0, 7, (-1598, 149, -1275, 206))]),), result.regions)
        self.assertEqual("scene", result.capture_info["reader"])
        self.assertIn("歌舞伎町一番街\t1.00", result.raw_ocr)
        self.assertEqual(1920, fake.read.call_args.kwargs["max_side"])

    def test_unchanged_pixels_are_not_read_again_and_changed_pixels_are(self):
        _, fake = self.read([line("入口", 0.99)])
        self.read([line("入口", 0.99)])
        # self.read installs a fresh fake each time; the second call must hit the frame cache.
        self.assertEqual(0, self.engine._scene.read.call_count)
        result, fake = self.read([line("出口", 0.99)], frame=self.frame(colour=250))
        self.assertEqual(1, fake.read.call_count)
        self.assertEqual("出口", str(result))

    def test_reader_failure_falls_back_to_the_classic_reader_for_the_session(self):
        api = MagicMock()
        api.__enter__.return_value = api
        api.Recognize.return_value = True
        api.GetUTF8Text.return_value = ""
        api.GetTSVText.return_value = ""
        native = SimpleNamespace(PyTessBaseAPI=MagicMock(return_value=api))
        broken = SimpleNamespace(read=MagicMock(side_effect=RuntimeError("model file is damaged")))
        self.engine._scene = broken
        with patch("scene_reader.installed", return_value=True), \
             patch.object(self.engine, "_native_engine", return_value=native), \
             patch.object(self.engine, "_capture", return_value=self.frame()), \
             patch.object(self.engine.english_guard, "detect", return_value=[]), \
             patch("scene_text.textured_rows", return_value=None), \
             patch("screen_engine.plain_horizontal_rows", return_value=[]):
            self.assertEqual("", str(self.engine.recognize_watched(self.region, "jpn", "", "ja", ())))
            self.assertIn("damaged", self.engine.scene_reader_status()["error"])
            self.assertFalse(self.engine.scene_reader_ready("ja"))
            # After a pause the reader is tried again, so a reinstall needs no restart.
            self.engine._scene_retry = 0
            self.assertTrue(self.engine.scene_reader_ready("ja"))
            self.assertEqual("", self.engine.scene_reader_status()["error"])
        self.assertTrue(native.PyTessBaseAPI.called)

    def test_other_languages_external_engine_and_disabled_reader_stay_classic(self):
        with patch("scene_reader.installed", return_value=True):
            for source in ("auto", "ja", "zh", "zt", "ko"):
                self.assertTrue(self.engine.scene_reader_ready(source), source)
            self.assertFalse(self.engine.scene_reader_ready("de"))
            self.assertFalse(self.engine.scene_reader_ready("ja", executable=r"C:\Tools\tesseract.exe"))
            self.engine.scene_reader_enabled = False
            self.assertFalse(self.engine.scene_reader_ready("ja"))
        self.assertFalse(self.engine.scene_reader_ready("ja"), "not installed")

    def test_text_running_into_our_own_window_is_dropped_not_half_translated(self):
        # The dashboard hides the left part of the sign, as in the 町一番街 -> "Tatsuya" report.
        masked = [(-1920, 100, -1500, 300)]
        cut = line("町一番街", 0.99, box=(425, 149, 645, 206))        # physical left edge -1495: touches the mask
        clear = line("営業中", 0.99, box=(600, 320, 720, 360))        # below the mask
        result, _ = self.read([cut, clear], frame=self.frame(masked=masked))
        self.assertEqual("営業中", str(result))
        self.assertEqual(1, result.capture_info["cut_by_overlay"])
        self.assertEqual(["営業中"], [value for value, _ in result.regions])

    def test_mask_contact_uses_a_margin_scaled_to_the_text(self):
        mask = [(0, 0, 100, 100)]
        self.assertTrue(_touches_mask((104, 10, 300, 40), mask))      # 4 px gap, 30 px text
        self.assertFalse(_touches_mask((140, 10, 300, 40), mask))
        self.assertFalse(_touches_mask((104, 200, 300, 230), mask))
        self.assertTrue(_touches_mask((50, 50, 80, 70), mask))

    def test_auto_hands_unread_lines_to_the_korean_recogniser_with_strict_acceptance(self):
        unread = line("才是苣 望め 手州丑", 0.41, box=(100, 100, 400, 140))
        api = MagicMock()
        api.__enter__.return_value = api
        api.Recognize.return_value = True
        api.GetUTF8Text.return_value = "안녕하세요"
        api.GetTSVText.return_value = "5\t1\t1\t1\t1\t1\t10\t10\t200\t40\t93\t안녕하세요\n"
        native = SimpleNamespace(PyTessBaseAPI=MagicMock(return_value=api))
        result, _ = self.read([unread], source="auto", language="chi_tra+chi_sim+kor+jpn", native=native)
        self.assertEqual("안녕하세요", str(result))
        # Word boxes split syllables; the reading keeps the recogniser's own spacing.
        api.GetUTF8Text.return_value = "창문을 열어 주세요.\n"
        api.GetTSVText.return_value = "".join("5\t1\t1\t1\t1\t%d\t10\t10\t40\t40\t95\t%s\n" % (n, w)
                                              for n, w in enumerate(("창", "문", "을", "열어", "주세요."), 1))
        spaced, _ = self.read([unread], frame=self.frame(colour=3), source="auto",
                              language="chi_tra+chi_sim+kor+jpn", native=native)
        self.assertEqual("창문을 열어 주세요.", str(spaced))
        api.GetUTF8Text.return_value = "안녕하세요"
        self.assertEqual((-1820, 100, -1520, 140), result.regions[0][1][0][2])
        # An unconfident or mostly non-Hangul reread stays silent.
        for text, score in (("안녕하세요", 61), ("Menu 가", 95)):
            api.GetUTF8Text.return_value = text
            api.GetTSVText.return_value = "5\t1\t1\t1\t1\t1\t10\t10\t200\t40\t%d\t%s\n" % (score, text)
            result, _ = self.read([unread], frame=self.frame(colour=score), source="auto",
                                  language="chi_tra+chi_sim+kor+jpn", native=native)
            self.assertEqual("", str(result), text)

    def test_single_read_keeps_more_detail_than_watching(self):
        fake = SimpleNamespace(read=MagicMock(return_value=[]))
        self.engine._scene = fake
        with patch("scene_reader.installed", return_value=True), \
             patch.object(self.engine, "_native_engine", return_value=object()), \
             patch.object(self.engine, "_capture", return_value=self.frame()), \
             self.engine.manual_capture():
            self.engine.recognize(self.region, "jpn", "", source="ja")
        self.assertEqual(2880, fake.read.call_args.kwargs["max_side"])


def _font():
    from PIL import ImageFont
    names = ["YuGothM.ttc", "meiryo.ttc", "msgothic.ttc"]
    folders = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts/opentype/noto"),
               Path("/usr/share/fonts/truetype/wqy")]
    names += ["NotoSansCJK-Regular.ttc", "wqy-zenhei.ttc"]
    for folder in folders:
        for name in names:
            if (folder / name).is_file():
                return ImageFont.truetype(str(folder / name), 36)
    return None


DATA = os.environ.get("LIVETRANSLATE_SCENE_DATA") or str(Path(__file__).resolve().parents[1] / "data")


@unittest.skipUnless(scene_reader.installed(DATA) and _font(), "needs the installed reader models and a Japanese font")
class RealModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = SceneReader(DATA, threads=2)

    def render(self, rows, size=(900, 300), background=(245, 246, 250), ink=(24, 30, 40)):
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new("RGB", size, background)
        draw = ImageDraw.Draw(image)
        for (x, y), text in rows:
            draw.text((x, y), text, font=_font(), fill=ink)
        return image

    def accepted(self, image):
        return [found.text for found in self.reader.read(image) if acceptable(found)]

    def test_reads_a_sentence_and_ignores_english_on_light_and_dark_pages(self):
        rows = [((40, 30), "Open the settings menu"), ((40, 120), "こんにちは。今日はいい天気です。"), ((40, 220), "Home  Go  OK")]
        for background, ink in (((245, 246, 250), (24, 30, 40)), ((20, 24, 34), (235, 238, 245))):
            with self.subTest(background=background):
                self.assertEqual(["こんにちは。今日はいい天気です。"], self.accepted(self.render(rows, background=background, ink=ink)))

    def test_plain_and_patterned_pages_without_foreign_text_stay_silent(self):
        from PIL import Image, ImageDraw
        self.assertEqual([], self.accepted(self.render([((40, 40), "Was this page helpful?"), ((40, 140), "+ - = [] O 0")])))
        stripes = Image.new("RGB", (640, 360), (200, 205, 215))
        draw = ImageDraw.Draw(stripes)
        for x in range(0, 640, 14):
            draw.rectangle((x, 0, x + 6, 360), fill=(40, 50, 90))
        self.assertEqual([], self.accepted(stripes))

    def test_box_surrounds_the_text_it_reports(self):
        image = self.render([((300, 120), "歌舞伎町一番街")])
        found = [item for item in self.reader.read(image) if acceptable(item)]
        self.assertEqual(["歌舞伎町一番街"], [item.text for item in found])
        left, top, right, bottom = found[0].box
        self.assertTrue(260 <= left <= 305 and 100 <= top <= 135, found[0].box)
        self.assertTrue(540 <= right <= 600 and 150 <= bottom <= 190, found[0].box)


if __name__ == "__main__":
    unittest.main()
