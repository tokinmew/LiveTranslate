"""Detector-based text reader for screens, photos and game/VR frames.

Tesseract is a document reader: it needs clean rows on a plain background and
invents characters from icons and scenery, which every later guard then has to
undo. This module first *finds* text lines with a neural detector and then reads
each line separately, returning a confidence per character. A street sign inside
a photo, a subtitle over a game and a paragraph in a browser all take the same
path, and English lines are simply recognised as English and skipped later.

It needs only packages the runtime already has (numpy, scipy, Pillow and
onnxruntime) plus two local ONNX files installed by ``extra_scene_reader.py``.
Nothing here downloads anything, and nothing is used unless both files are
present with their pinned identity.

Models: PP-OCRv6 "small" multilingual detection and recognition (Apache-2.0),
as published in the RapidOCR 3.10.1 wheel on PyPI. One recognition model covers
Simplified and Traditional Chinese, Japanese, English and the Latin-script
European languages. It has no Hangul, so rows it cannot read are handed to the
caller's Korean recogniser (see ``ScreenEngine``): the detector still finds and
isolates each Korean row, which is the part Tesseract is weakest at.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
import math
import os
from pathlib import Path
import threading

FOLDER = "scene-reader"
# name -> (bytes, SHA-256). The same digests are published in RapidOCR's
# default_models.yaml for multi_PP-OCRv6_det_small / multi_PP-OCRv6_rec_small.
MODELS = {
    "det.onnx": (9929594, "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"),
    "rec.onnx": (21234383, "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"),
}
DET_THRESHOLD = 0.3      # probability that a pixel belongs to text
DET_BOX_SCORE = 0.6      # mean probability of one connected text area
DET_UNCLIP = 1.6         # the detector predicts a shrunken core; grow it back
REC_HEIGHT = 48
REC_MAX_WIDTH = 48 * 40  # one very long row; longer rows are squeezed
REC_BATCH = 8
MAX_LINES = 160          # per frame, largest areas first


@dataclass
class Glyph:
    char: str
    confidence: float    # 0..1
    start: float         # fraction of the line's reading length
    end: float


@dataclass
class Line:
    text: str
    confidence: float                 # mean character confidence, 0..1
    box: tuple                        # axis-aligned (left, top, right, bottom) in image pixels
    quad: tuple = ()                  # four (x, y) corners, reading order, for slanted text
    angle: float = 0.0                # degrees, counter-clockwise positive
    vertical: bool = False            # read top-to-bottom
    glyphs: list = field(default_factory=list)

    def span_box(self, start, end):
        """Approximate box of characters [start, end) inside this line."""
        chosen = self.glyphs[start:end]
        if not chosen or (start == 0 and end >= len(self.glyphs)):
            return self.box
        first, last = chosen[0].start, chosen[-1].end
        left, top, right, bottom = self.box
        if self.vertical:
            height = bottom - top
            return (left, math.floor(top + first * height), right, math.ceil(top + last * height))
        width = right - left
        return (math.floor(left + first * width), top, math.ceil(left + last * width), bottom)


_identity_cache = {}
_identity_lock = threading.Lock()


def model_paths(data_dir):
    root = Path(data_dir) / FOLDER
    return {name: root / name for name in MODELS}


def installed(data_dir):
    """True only when both model files exist with their pinned size and SHA-256."""
    for name, path in model_paths(data_dir).items():
        size, digest = MODELS[name]
        try:
            info = path.stat()
        except OSError:
            return False
        if info.st_size != size or path.is_symlink():
            return False
        key = (str(path), info.st_size, info.st_mtime_ns)
        with _identity_lock:
            known = _identity_cache.get(key)
        if known is None:
            try:
                with path.open("rb") as handle:
                    known = hashlib.file_digest(handle, "sha256").hexdigest() == digest
            except OSError:
                # A model may disappear or become unreadable after stat().
                return False
            with _identity_lock:
                _identity_cache[key] = known
        if not known:
            return False
    return True


def default_threads():
    # Leave most cores to the game or browser the user is actually watching.
    cores = os.cpu_count() or 4
    return max(2, min(6, cores // 2))


class SceneReader:
    """Lazy, thread-safe wrapper around the two ONNX sessions."""

    def __init__(self, data_dir, threads=None, session_factory=None):
        self.paths = model_paths(data_dir)
        self.threads = threads or default_threads()
        self._factory = session_factory
        self._lock = threading.Lock()
        self._det = None
        self._rec = None
        self._characters = None
        self._lines = OrderedDict()   # crop digest -> recognised line content

    # -- sessions ---------------------------------------------------------
    def _session(self, path):
        if self._factory is not None:
            return self._factory(path)
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])

    def _load(self):
        if self._det is None:
            self._det = self._session(self.paths["det.onnx"])
            self._rec = self._session(self.paths["rec.onnx"])
            listed = self._rec.get_modelmeta().custom_metadata_map.get("character", "")
            if not listed:
                raise RuntimeError("The text reader model has no character list. Reinstall the scene reader.")
            # Index 0 is the CTC blank; the final entry is a space.
            self._characters = ["", *listed.split("\n"), " "]

    def close(self):
        with self._lock:
            self._det = self._rec = self._characters = None
            self._lines.clear()

    # -- detection --------------------------------------------------------
    @staticmethod
    def _detector_size(width, height, max_side):
        ratio = 1.0
        if max(width, height) > max_side:
            ratio = max_side / max(width, height)
        elif min(width, height) < 480:
            # Small selections hold small text. Enlarge them for the detector.
            ratio = min(3.0, 480 / min(width, height), max_side / max(width, height))
        return (max(32, round(width * ratio / 32) * 32), max(32, round(height * ratio / 32) * 32))

    def _detect(self, image, max_side):
        import numpy as np
        from PIL import Image
        from scipy import ndimage

        width, height = image.size
        det_w, det_h = self._detector_size(width, height, max_side)
        resized = image if (det_w, det_h) == (width, height) else image.resize((det_w, det_h), Image.Resampling.BILINEAR)
        # The network was trained on blue-green-red input scaled to -1..1.
        data = np.asarray(resized, dtype=np.float32)[:, :, ::-1]
        data = (data / 255.0 - 0.5) / 0.5
        data = np.ascontiguousarray(data.transpose(2, 0, 1)[None])
        name = self._det.get_inputs()[0].name
        probability = self._det.run(None, {name: data})[0][0, 0]
        mask = ndimage.binary_dilation(probability > DET_THRESHOLD, structure=np.ones((2, 2), bool))
        labels, count = ndimage.label(mask, structure=np.ones((3, 3), int))
        if not count:
            return []
        scores = ndimage.mean(probability, labels, index=range(1, count + 1))
        sx, sy = width / det_w, height / det_h
        found = []
        for index, area in enumerate(ndimage.find_objects(labels), start=1):
            if area is None or scores[index - 1] < DET_BOX_SCORE:
                continue
            rows, cols = area
            if rows.stop - rows.start < 3 or cols.stop - cols.start < 3:
                continue
            ys, xs = np.nonzero(labels[area] == index)
            xs = xs + cols.start + 0.5
            ys = ys + rows.start + 0.5
            quad = self._oriented_box(np, xs, ys)
            quad = [(min(max(x * sx, 0), width), min(max(y * sy, 0), height)) for x, y in quad]
            found.append(quad)
        return found

    @staticmethod
    def _oriented_box(np, xs, ys):
        """Smallest text-aligned rectangle around one detected area, grown back to glyph size."""
        cx, cy = xs.mean(), ys.mean()
        angle = 0.0
        if len(xs) >= 12:
            covariance = np.cov(np.vstack((xs - cx, ys - cy)))
            values, vectors = np.linalg.eigh(covariance)
            major = vectors[:, int(np.argmax(values))]
            spread = math.sqrt(max(values.max(), 1e-6) / max(values.min(), 1e-6))
            candidate = math.atan2(major[1], major[0])
            # Fold to -90..90 degrees; treat a near-vertical axis as upright vertical text.
            if candidate > math.pi / 2:
                candidate -= math.pi
            elif candidate < -math.pi / 2:
                candidate += math.pi
            # Short labels have no reliable direction. Tiny slants are noise.
            if spread >= 2.0 and math.radians(3) <= abs(candidate) <= math.radians(40):
                angle = candidate
        cos, sin = math.cos(angle), math.sin(angle)
        along = (xs - cx) * cos + (ys - cy) * sin
        across = -(xs - cx) * sin + (ys - cy) * cos
        a0, a1, c0, c1 = along.min(), along.max(), across.min(), across.max()
        width, height = a1 - a0 + 1, c1 - c0 + 1
        grow = width * height * DET_UNCLIP / (2 * (width + height))
        a0, a1, c0, c1 = a0 - grow, a1 + grow, c0 - grow, c1 + grow

        def point(a, c):
            return (cx + a * cos - c * sin, cy + a * sin + c * cos)
        # Reading order: top-left, top-right, bottom-right, bottom-left.
        return [point(a0, c0), point(a1, c0), point(a1, c1), point(a0, c1)]

    # -- recognition ------------------------------------------------------
    @staticmethod
    def _crop(image, quad):
        from PIL import Image
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
        width = max(1, round(math.hypot(x1 - x0, y1 - y0)))
        height = max(1, round(math.hypot(x3 - x0, y3 - y0)))
        axis_aligned = abs(y1 - y0) < 0.5 and abs(x3 - x0) < 0.5
        if axis_aligned:
            crop = image.crop((math.floor(x0), math.floor(y0), math.ceil(x2), math.ceil(y2)))
        else:
            crop = image.transform((width, height), Image.Transform.QUAD,
                                   (x0, y0, x3, y3, x2, y2, x1, y1), Image.Resampling.BICUBIC)
        vertical = crop.height >= 1.5 * crop.width
        if vertical:
            # Upright vertical CJK is read as a row turned a quarter counter-clockwise.
            crop = crop.transpose(Image.Transpose.ROTATE_90)
        return crop, vertical

    def _recognise(self, crops):
        """Return (text, glyphs) per crop. Unchanged crops are served from a small cache."""
        import numpy as np
        from PIL import Image

        results = [None] * len(crops)
        pending = []
        for index, crop in enumerate(crops):
            key = hashlib.blake2b(crop.tobytes() + bytes(str(crop.size), "ascii"), digest_size=16).digest()
            cached = self._lines.get(key)
            if cached is not None:
                self._lines.move_to_end(key)
                results[index] = cached
            else:
                pending.append((crop.width / max(1, crop.height), index, key))
        pending.sort()
        name = self._rec.get_inputs()[0].name
        for begin in range(0, len(pending), REC_BATCH):
            group = pending[begin:begin + REC_BATCH]
            widths = [min(REC_MAX_WIDTH, max(8, math.ceil(REC_HEIGHT * ratio))) for ratio, _, _ in group]
            batch_width = max(max(widths), REC_HEIGHT * 2)
            batch = np.zeros((len(group), 3, REC_HEIGHT, batch_width), dtype=np.float32)
            for row, ((_, index, _), width) in enumerate(zip(group, widths)):
                resized = crops[index].resize((width, REC_HEIGHT), Image.Resampling.BILINEAR)
                data = np.asarray(resized, dtype=np.float32)[:, :, ::-1]
                batch[row, :, :, :width] = ((data / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)
            output = self._rec.run(None, {name: batch})[0]
            best = output.argmax(axis=2)
            score = output.max(axis=2)
            steps = output.shape[1]
            for row, ((_, index, key), width) in enumerate(zip(group, widths)):
                used = max(1e-6, width / batch_width)
                glyphs = []
                previous = 0
                for step in range(steps):
                    token = int(best[row, step])
                    if token and token != previous and token < len(self._characters):
                        position = min(1.0, (step + 0.5) / steps / used)
                        glyphs.append([self._characters[token], float(score[row, step]), position])
                    previous = token
                results[index] = self._finish_glyphs(glyphs)
                self._lines[key] = results[index]
                if len(self._lines) > 768:
                    self._lines.popitem(last=False)
        return results

    @staticmethod
    def _finish_glyphs(raw):
        """Turn character centres into contiguous extents and trim outer spaces."""
        while raw and raw[0][0].isspace():
            raw.pop(0)
        while raw and raw[-1][0].isspace():
            raw.pop()
        glyphs = []
        for index, (char, confidence, centre) in enumerate(raw):
            before = raw[index - 1][2] if index else max(0.0, centre - (raw[1][2] - centre if len(raw) > 1 else centre))
            after = raw[index + 1][2] if index + 1 < len(raw) else min(1.0, centre + (centre - raw[index - 1][2] if index else 1 - centre))
            start = 0.0 if index == 0 else (before + centre) / 2
            end = 1.0 if index + 1 == len(raw) else (centre + after) / 2
            glyphs.append(Glyph(char, confidence, start, end))
        return "".join(glyph.char for glyph in glyphs), glyphs

    # -- public -----------------------------------------------------------
    def read(self, image, max_side=1920):
        """Find and read every text line in an RGB PIL image."""
        from PIL import Image
        if not isinstance(image, Image.Image):
            raise TypeError("The scene reader needs a PIL image.")
        if image.mode != "RGB":
            image = image.convert("RGB")
        with self._lock:
            self._load()
            quads = self._detect(image, max_side)
            if not quads:
                return []

            def area(quad):
                return math.hypot(quad[1][0] - quad[0][0], quad[1][1] - quad[0][1]) * \
                    math.hypot(quad[3][0] - quad[0][0], quad[3][1] - quad[0][1])
            quads = sorted(quads, key=area, reverse=True)[:MAX_LINES]
            prepared = [self._crop(image, quad) for quad in quads]
            recognised = self._recognise([crop for crop, _ in prepared])
        lines = []
        for quad, (_, vertical), (text, glyphs) in zip(quads, prepared, recognised):
            # A detected area the recogniser could not read is kept with empty
            # text: it may be a script this model lacks, such as Hangul.
            xs = [point[0] for point in quad]
            ys = [point[1] for point in quad]
            box = (math.floor(min(xs)), math.floor(min(ys)), math.ceil(max(xs)), math.ceil(max(ys)))
            angle = -math.degrees(math.atan2(quad[1][1] - quad[0][1], quad[1][0] - quad[0][0]))
            scores = [glyph.confidence for glyph in glyphs if not glyph.char.isspace()]
            lines.append(Line(text, sum(scores) / len(scores) if scores else 0.0, box, tuple(quad),
                              round(angle, 1), vertical, glyphs))
        # Reading order: top to bottom, then left to right.
        lines.sort(key=lambda line: (line.box[1], line.box[0]))
        return lines


# -- acceptance -------------------------------------------------------------
# These limits replace the icon/fragment heuristics needed for Tesseract. They
# are deliberately simple: a line needs real foreign glyphs, read confidently.
# Korean rows are found by the detector and read by the caller's Korean recogniser.
SUPPORTED_SOURCES = frozenset(("auto", "ja", "zh", "zt", "ko"))
LONG_MEAN = 0.80         # three or more foreign glyphs
PAIR_MEAN = 0.90         # exactly two
SINGLE_MIN = 0.97        # one glyph: icons and bullets look like 口 一 日 田
GLYPH_FLOOR = 0.35       # one unreadable glyph spoils a short label
ICON_LIKE = frozenset("一二三十口回ロノニヘへくエ工リ全図圖图丨丿丶日田目白臼甲由凸凹〇○")


def _foreign(char):
    from foreign_text import script
    return script(char) in ("han", "ja", "zt")


def acceptable(line):
    """Whether a recognised line is trustworthy Chinese or Japanese text."""
    scores = [glyph.confidence for glyph in line.glyphs if _foreign(glyph.char)]
    count = len(scores)
    if not count:
        return False
    mean = sum(scores) / count
    if count == 1:
        only = next(glyph.char for glyph in line.glyphs if _foreign(glyph.char))
        others = sum(not glyph.char.isspace() for glyph in line.glyphs) - 1
        left, top, right, bottom = line.box
        return (mean >= SINGLE_MIN and only not in ICON_LIKE and others <= 2
                and min(right - left, bottom - top) >= 14)
    if min(scores) < GLYPH_FLOOR:
        return False
    if count == 2:
        return mean >= PAIR_MEAN
    return mean >= LONG_MEAN


def hangul_candidate(line):
    """A detected line this model could not read; possibly Korean.

    The recogniser has no Hangul. On Korean text it returns almost nothing, or
    a few unsure look-alike glyphs, for an area that clearly holds a row of text.
    """
    left, top, right, bottom = line.box
    short, long = sorted((right - left, bottom - top))
    if short < 12 or long < 28:
        return False
    letters = [glyph for glyph in line.glyphs if not glyph.char.isspace()]
    expected = long / short            # roughly one square glyph per line height
    if len(letters) < 0.4 * expected:
        return expected >= 1.6          # room for two or more glyphs, yet nearly empty
    confident_latin = sum(glyph.char.isascii() and glyph.confidence >= 0.85 for glyph in letters)
    return line.confidence < 0.75 and confident_latin < 0.5 * len(letters)


def merge_overlaps(lines):
    """Join detections that describe the same row.

    The detector sometimes reports a row twice: once for its first glyph and
    once for the whole row. Keep the fuller reading with the combined extent.
    """
    kept = []
    for line in sorted(lines, key=lambda item: (len(item.text.strip()), item.confidence), reverse=True):
        left, top, right, bottom = line.box
        absorbed = False
        for index, other in enumerate(kept):
            o_left, o_top, o_right, o_bottom = other.box
            across = min(right, o_right) - max(left, o_left)
            down = min(bottom, o_bottom) - max(top, o_top)
            if across <= 0 or down <= 0:
                continue
            same_row = (down >= 0.6 * min(bottom - top, o_bottom - o_top) if not line.vertical
                        else across >= 0.6 * min(right - left, o_right - o_left))
            inside = across * down >= 0.7 * (right - left) * (bottom - top)
            repeated = line.text.strip() and line.text.strip() in other.text
            if same_row and repeated:
                box = (min(left, o_left), min(top, o_top), max(right, o_right), max(bottom, o_bottom))
                kept[index] = Line(other.text, other.confidence, box, other.quad, other.angle, other.vertical, other.glyphs)
                absorbed = True
                break
            if inside:
                absorbed = True        # a smaller, weaker reading of the same pixels
                break
        if not absorbed:
            kept.append(line)
    return kept


def located_regions(lines, source, origin=(0, 0), scale=(1.0, 1.0)):
    """Convert accepted lines to the engine's (text, [(start, end, box)]) regions.

    Each foreign segment gets its own measured span so a caption can sit on a
    Japanese phrase that shares its row with English. ``origin`` and ``scale``
    map reader pixels to physical desktop pixels.
    """
    from foreign_text import located_foreign_segments
    left, top = origin
    sx, sy = scale

    def physical(box):
        return (math.floor(left + box[0] * sx), math.floor(top + box[1] * sy),
                math.ceil(left + box[2] * sx), math.ceil(top + box[3] * sy))

    regions, details = [], {}
    for line in lines:
        text = line.text
        # A dictionary entry is one character, so glyphs align with the text.
        if len(text) != len(line.glyphs):
            segments = [(0, len(text))] if text.strip() else []
            spans = [(0, len(text), physical(line.box))] if segments else []
        else:
            segments = [(start, stop) for _, _, start, stop in located_foreign_segments(text, source)]
            spans, cursor = [], 0
            for start, stop in segments:
                if text[cursor:start].strip():
                    spans.append((cursor, start, physical(line.span_box(cursor, start))))
                spans.append((start, stop, physical(line.span_box(start, stop))))
                cursor = stop
            if text[cursor:].strip():
                spans.append((cursor, len(text), physical(line.span_box(cursor, len(text)))))
        if not segments:
            continue
        regions.append((text, spans))
        for _, _, box in spans:
            details[box] = {"vertical": line.vertical, "angle": line.angle}
    return regions, details
