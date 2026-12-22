# 0.8.4 manual test cards

These are checks by a person. File-based tests, saved screenshots and a
successful compile do not mark any of them passed. Audio stays off.
Record each line as PASS / FAIL / NOT RUN with the installed version.

When something fails, do not describe it from memory: open
**Capture area → Preview captured view…**, take a screenshot of the Preview
window, and send that picture with the transcript entry. That one picture
tells the developers which stage failed.

---

## Card T (Tokin, PC, about 15 minutes)

Keep the test page and dashboard on one monitor for T1–T5; another monitor can
stay connected. No Windows display settings need to change.
Use the authored test page `qa/fixtures/ScreenTest.html` in its own browser
window, and select **Japanese** unless a step says otherwise.

**T0 – Install.** Update to 0.8.4. In **Settings → Language files** press
**Install text reader…** and let it finish. The line under the buttons should
end with "Photo and game text reader ready."

**T1 – Outline shows the target.** Press **Read once**. A thin outline should
flash around the area being read. If it flashes on a different monitor from
the one you are looking at, choose the right display under **Capture area**
and compare Preview with the browser before repeating. This establishes the
selected target; the earlier old-sign report is still open until that comparison.
Record: which display was outlined, and whether it was the one you expected.

**T2 – Single monitor, dashboard on top.** Turn **Watch screen** on. Leave the
dashboard open on top of part of the browser (do not minimize it). Show the
Japanese sign, then the greeting, then English only, then Clear text.
Expected: sign → *Kabuki-cho Main Street* (or close); greeting → *Hello* and
a sentence about nice weather; English only and Clear → the overlay clears.
The "covered by a LiveTranslate window" error should not appear.

**T3 – Half-covered text is skipped.** Untick **Settings → Read text behind
this window**, press Done, and drag the dashboard so it covers the left half
of the sign. Expected: no caption for the half-visible sign (previously a
wrong caption such as "Tatsuya"). Tick the option again afterwards.

**T4 – Whole photo without drawing an area.** Open the Tokyo street article
in the browser, target the **display** (not a drawn area), press **Read
once**. Expected: the red arch is captioned in place; a few smaller signs may
be captioned too. Repeat once with **Auto** selected: the arch should still be
read as Japanese because other signs in the photo contain kana.

**T5 – Kanji-only sign under Auto.** Back on the test page, select **Auto**,
show only the Japanese sign, press **Read once**. With **Settings →
Kanji-only text (Auto)** on "Decide from nearby text" it may still be read as
Chinese (nothing nearby says otherwise). Set it to **Japanese**, Done, read
again. Expected: Japanese heading and the street-name translation.

**T6 – Small and vertical labels are readable.** On the Tokyo photo, look at
the captions on small or vertical signs. Expected: the English is large enough
to read; it may cover a little more than the sign itself. Report any caption
that covers something it should not.

**T7 – Two monitors (only after T1–T6).** Use the second monitor if available.
Put the test page on the non-primary display, choose that display under
**Capture area**, repeat T2 briefly. Then choose **Primary display** while the
page is still on the other monitor and press Read once: the outline must show
on the primary display, and the result must describe what is on *that*
display.

Stop at the first reproducible blocker and send the Preview picture.

---

## Card A (A51, Quest 3S + Virtual Desktop, one short evening)

Run only after Tokin reports T1–T4 working. Start VRChat **through SteamVR**
(VRChat is a SteamVR application; Virtual Desktop alone is not enough).

**A0 – Install.** Update to 0.8.4 and install the text reader as in T0.
Record the version shown in the dashboard.

**A1 – Native captions appear (no screen reading involved).** Settings → VR
captions → Start VR captions. Type `窓を開けてください。` into the text box
and translate. Expected: the English appears as a card in front of you inside
the headset, without opening the desktop view. Record: visible yes/no,
readable yes/no, roughly how far away it looks.

**A2 – Opacity and position.** Move the background opacity slider to 0, 50
and 100 percent. Expected: the background changes, the text stays solid.
Restart the captions and confirm the setting was kept.

**A3 – VRChat text.** Capture area → **Application window** → VRChat. Open
**Preview captured view…** from the desktop view and screenshot it. Stand in
front of a world sign or menu with Japanese text and press Read once.
Record: does the Preview picture show the VRChat view, and was the sign read?
If Preview is black or shows "did not provide a frame", try **Visible
application** with the VRChat window left uncovered on the desktop, and
record which of the two modes produced a picture.

**A4 – The "Home" spam scene.** Go to the place where "Home" kept appearing
with no Japanese on screen and leave watching on for one minute.
Record: any caption at all? If yes, send the Preview picture and the
transcript entry (it shows what the reader claimed to see).

**A5 – Dashboard in the headset.** While SteamVR is running, check that the
LiveTranslate dashboard is still visible in the Virtual Desktop desktop view
with watching on. (Outside VR it is deliberately hidden from captures.)

Also check Virtual Desktop's desktop view **before SteamVR starts**. If the
dashboard disappears from that stream while watching, turn off **Read text
behind this window** and record the result. SteamVR detection cannot establish
that every other desktop-streaming session is active.

Anything not reached is NOT RUN, not FAIL.

---

## Result record

```text
Card / step:
Tester / date / installed version:
Capture area label (as shown) and selected language:
Text reader installed: yes / no
Expected text and meaning:
Preview picture attached: yes / no
Transcript entry (source line and English):
Overlay: position, readable, cleared when text went away:
Result: PASS | FAIL | NOT RUN
```
