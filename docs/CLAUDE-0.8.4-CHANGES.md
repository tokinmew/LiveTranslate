# 0.8.4: what changed and why

Prepared by Claude on 2026-12-15 on top of the uncommitted 0.8.3 working
tree. Unsigned, untagged, unpublished. Nothing here is a human PASS.

How this was checked: the backend test suite (548 tests, 502 of them the
existing ones), three pure C# check programs run under Mono, a Mono compile
of the whole UI as C# 5, and replays of the saved evidence screenshots through
the real engine. Not checked: anything that needs Windows itself. No GUI was
launched, no capture API ran, no headset, no signed update. Treat every UI
change below as "compiles and the logic is tested", not "seen working".

## 1. New text reader (the main accuracy change)

**Problem.** Tesseract is a document reader. It needs clean rows on a plain
background and it invents characters from icons and scenery. Most of
`ocr_guard.py`, `scene_text.py`, the English helper process and the
"desktop proof" rereads exist to undo that, and each new field report added
another special case (LT-011, 021, 029, 031, 032, 034, 035, 050, 053, 054).
Two attempts to make it find a sign inside a photo failed (LT-053).

**Change.** `backend/scene_reader.py` adds a detector-based reader: one model
finds every line of text in the picture, a second reads each line and gives a
confidence per character. It uses only numpy, scipy, Pillow and onnxruntime,
all already in the runtime (onnxruntime is a dependency of faster-whisper).
The two model files (PP-OCRv6 small, Apache-2.0, 31 MiB) are optional and are
installed by `backend/extra_scene_reader.py` from the pinned RapidOCR 3.10.1
wheel on PyPI: pinned URL, size and SHA-256 for the wheel and for each model,
then the existing Defender scan. No code from that wheel is installed or run.

`ScreenEngine.recognize` uses the reader for Auto, Japanese, both Chinese
profiles and Korean when the files are installed, no external Tesseract path
is set, and the reader has not failed. Otherwise the classic path runs
exactly as before. If the reader throws, the frame falls back to the classic
path and the reader is retried two minutes later.

- Acceptance is three numbers instead of a rule set (`scene_reader.acceptable`):
  mean character confidence 0.80 for three or more foreign glyphs, 0.90 for
  two, 0.97 for one, and a single glyph is never an icon look-alike
  (口 田 白 一 日 ...). English lines are simply read as English and dropped.
- Korean: the recognition model has no Hangul. Rows it cannot read are
  cropped and given to the existing Tesseract Korean model
  (`ScreenEngine._korean_line`), accepted only as confident Hangul. The
  detector isolating the row is what helps; Korean improves too.
- Each foreign phrase gets its own measured box, so a Japanese phrase inside
  an English row is captioned in place (`scene_reader.located_regions`).
- Vertical columns are read, and slanted lines report an angle. Regions carry
  optional `vertical` / `angle` fields for the renderer (see section 6).
- Unchanged lines are not re-read (per-line cache), and an unchanged frame
  still costs nothing (existing frame digest).

**Evidence (file-based).**

| Input | Classic reader | New reader |
|---|---|---|
| `tokyo-photo-browser.png`, whole screenshot, Japanese or Auto | nothing | 歌舞伎町一番街, 小松ビル, 東南 (vertical), 劇場通り (vertical), each with its box |
| `browser-greeting.png`, whole page | full greeting (with the 0.8.3 proof) | full greeting, one read, two sentence boxes |
| 132 generated sentences (ja, zh, zt, ko; 16/24/40 px; light and dark; own profile and Auto) | 70 exact, 91 present | 132 exact |
| 40 negatives (English pages with an icon row, 8 patterns) | 28 silent | 40 silent |

The generated controls use Linux fonts, and the classic reader ran with a
Tesseract stand-in for the Windows English helper, so its numbers are not the
ones GPT measured on Windows. The point of the table is the right-hand
column and the two real screenshots. Details: `evidence/reader-comparison.jsonl`,
`evidence/end-to-end-routing.txt` in the handoff package.

Cost: about 0.9 s per changed 720p frame on the 2-core test machine without a
GPU. Expect a fraction of that on a desktop CPU. It has not been measured next
to VRChat; that is the first thing to measure with A51.

Files: `backend/scene_reader.py`, `backend/extra_scene_reader.py`,
`backend/screen_engine.py`, `scripts/Install scene reader.cmd`,
`ui/ScreenReading.cs` (install button), `ui/Dashboard.cs`,
`docs/THIRD_PARTY.md`. Tests: `test_scene_reader.py` (29),
`test_extra_scene_reader.py` (5).

## 2. Single monitor: the dashboard no longer hides what it reads

**Problem.** On one monitor the dashboard sits on the text. The worker masks
our windows white, so watching reported "50% covered", then stopped with
"The selected area is covered by a LiveTranslate window" (LT-013, 024, 029,
and the error in `automatic-old-sign-and-error.png`). Read once worked around
it by making the windows transparent for a moment, which flashes.

**Change.** While watching is armed or a read is pending on a display or
area target, the dashboard and Settings are marked
`WDA_EXCLUDEFROMCAPTURE`, the same flag the caption overlays already use.
The worker already skips masking windows that carry it. Read once no longer
needs to make an excluded window transparent. Setting: **Settings →
Dashboard → Read text behind this window**, on by default, saved in
`config/screen-reading.json`.

Side effects, by design: during that time the dashboard is also missing from
screenshots, screen sharing and desktop streams. Therefore it is suspended
whenever SteamVR is running (a headset user sees the desktop through a
stream) and for application-window targets (not needed, and the visible
application mode counts any window above the target as cover).
`ScreenReadingRules.HideFromCapture` holds the rule; 9 pure checks.

## 3. Text cut by our own window is skipped

**Problem.** In the supplied screenshot the watcher read `町一番街` (the
right half of the sign, the rest was under the dashboard) and translated it
as "Tatsuya", in the same second as the coverage error.

**Change.** The capture records the rectangles it masked. Any text row that
touches one is dropped before translation, in both readers
(`screen_engine._touches_mask`, applied in `finish`). The status line says
why. Test: `test_text_running_into_our_own_window_is_dropped_not_half_translated`.

## 4. Kanji-only text under Auto (LT-055)

**Problem.** `歌舞伎町一番街` has no kana, so Auto sent it to the Chinese
model: "It's a place to go".

**Change.** `Worker._han_language` decides in this order: characters that
exist only in Simplified Chinese stay Chinese; kana in the same frame means
Japanese; kana seen in the same watch within three minutes means Japanese;
the user's setting (**Settings → Kanji-only text (Auto)**: decide from nearby
text / Japanese / Chinese Simplified / Chinese Traditional); otherwise the
previous detector, unchanged. Typed text never uses screen context. The
translation cache is keyed by the chosen language so a sign is re-translated
when context appears. On the Tokyo screenshot under Auto the arch now routes
to the Japanese model because other signs contain kana. Tests:
`test_screen_routing.py` (12; 9 fail on the 0.8.3 tree).

## 5. Read once

- **LT-065.** One-shot reads now pass the selected profile to the engine,
  like watching and Preview. Five test doubles gained `**options`.
- **Target outline (LT-047, LT-059).** Read once and choosing a display flash
  a thin outline around the area that will be read (`CaptureCue`). It is
  click-through, never takes focus, is excluded from capture, and is not
  shown for application targets.

On LT-047 itself: the frame cache is keyed by a digest of the captured
pixels, so a fresh Read once cannot return an old result unless the pixels
were the same. The screenshot also shows the watcher reading half the sign
and then being fully covered, on the captured display, seconds before the
two reads. So the captured display was still showing the sign, and the
"overlay on another monitor" is where it was read. That is an inference
from code and screenshots; the Preview check in card T1 confirms or refutes
it in one step.

## 6. Readable labels (LT-056, partly)

**Problem.** Labels were fitted into the exact source box. English is longer
than the text it replaces, so on a small or vertical sign it shrank to 6–9 px.

**Change.** `ui/CaptionFit.cs`: if the English cannot be read at 14 px (at
1080 rows; scaled with display height) inside its box, the label grows around
the same centre, stays inside the captured view, and never grows over another
label. A grown label uses the sampled panel colour instead of the repair
image. Labels that already fit are untouched, so the exact-box behaviour and
its fixtures are unchanged. 15 pure checks. Not done: rotated or
perspective-matched text. The worker now sends `vertical` and `angle`, the
renderer ignores them.

## 7. Review of the 0.8.3 changes (kept as they are)

- Manual/watch ownership (LT-048): logic reviewed; the 22 pure checks pass
  under Mono. Correct as far as it can be judged without a window.
- Initial-empty clear (LT-049): correct; covered by the existing two tests.
- Sentence-gap proof (LT-050): works on the real screenshot in replay. With
  the new reader installed it is no longer on the path for CJK.
- DPI capture scope (LT-051): reasonable and harmless; not verifiable here.
- SteamVR overlay interop: the eight function-table slots (1, 2, 21, 34, 41,
  42, 46, 60) were compared with Valve's `openvr_capi.h` v2.5.1 and all match.

## 8. Contract changes for whoever edits next

- `ScreenEngine.recognize(..., source=...)` is now always passed by the worker.
- Worker request field `han_default`: `""`, `"ja"`, `"zh"`, `"zt"`.
- Region fields `vertical: true` and `angle: <degrees>` may be present.
- Status field `scene_reader: {installed, enabled, error}`.
- Environment `LIVETRANSLATE_SCENE_READER=0` forces the classic reader.
- `LocatedText.region_details`, `capture_info.reader`, `capture_info.cut_by_overlay`.
- `ui/LayoutFiles.cs` was regenerated with `tools/build_layout_sources.py`
  for the new files; packed bytes of unchanged entries were kept. Regenerate
  it on Windows before a release build.
- New UI code is C# 5 (the framework `csc`), like the rest.

## 9. Not changed

Audio (on hold), the updater and signing, application-window capture
(PrintWindow / visible mode), the native VR overlay, the classic reader and
all its guards (still the fallback and still used for other languages).
