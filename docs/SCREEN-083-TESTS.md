# 0.8.3 Read once and capture-target retest

These are manual checks. File-based OCR/mocks and compilation do not mark them
passed. Leave audio off. Keep single-monitor use the first priority.

## First: identify the actual pixels

With the greeting visible, use **Preview inside LiveTranslate**, not a screenshot
of the browser itself. Confirm the captured image contains
**こんにちは。今日はいい天気です。**. If it still contains **歌舞伎町一番街**,
select the correct browser/window or display, or redraw a fixed area around the
changing text panel. Moving the dashboard does not change its capture target.

Keep the authored test page in its own browser window. A full chat window can
also contain foreign text from earlier messages. Select Japanese for the first
test, then repeat with Auto as a separate accuracy check.

## Read once

1. Confirm installed version 0.8.3 after using the normal in-app updater.
2. Turn watching off. Read the sign once, change to greeting, then Read once
   again. Old anchored labels should clear as the new read starts; the result
   should be Hello plus a statement about today's nice weather, not the sign.
   Each SCREEN entry/status identifies its selected capture target.
3. Select English only or Clear text and Read once. The old source overlay
   should stay clear; a SCREEN CHECK outcome should explain no supported text
   was accepted. Transcript history is retained as history.
4. Turn watching on and repeat sign → greeting → Read once → Clear text. The
   manual read should temporarily pause watching and own its result, then
   fresh watching should replace/clear it. An old pre-click automatic frame
   must not repaint the old sign. Watch off during a read must stay off.

## Monitors and failures

Check the target's Display identifiers in Capture area, Preview and caption
headers. With two monitors, put the greeting on the chosen display and keep
the other display unchanged; verify the chosen image/overlay location. Repeat
after switching visible-application → drawn-area → primary-display modes.
Move/resize and minimize/restore the chosen browser; no stale source labels
should remain on another window. An unavailable/covered source should show
an error, not a fresh-looking old translation. Do not change Windows settings.

Report PASS / FAIL / NOT RUN, capture label, selected language, the actual
Preview image, accepted source, English result and delay. The source-target
cause of the original old-sign report remains unconfirmed until Preview is
compared. Whole-photo localization, tiny vertical/perspective text, Han-only
Auto ambiguity and actual headset checks remain open; audio stays on hold.
