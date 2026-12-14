# 0.8.2 screen test card

Install through Settings > Updates > Check for updates > Download and restart.
Confirm installed version 0.8.2. Leave audio off for this screen-only batch.
Developer checks do not mark any of these manual cases passed.

1. **Browser capture.** Keep the target browser visible. Select Capture area > Visible application (browsers) > the target browser, then Preview. Confirm the correct client image appears without the old no-frame error. Recognition can still be empty on a busy photo; capture and translation are separate checks.
2. **Clear positive and negative.** Download [the offline authored test page](../qa/fixtures/ScreenTest.html) and open it in the browser. Select Japanese, turn Watch screen on and minimize the dashboard. Check the Japanese sign/greeting, then English only and Clear text. Check correct meaning and placement, clearing, and 60 seconds without invented captions. Transcript history may remain after the overlay clears.
3. **Real photo.** On the Tokyo arch photo, choose Japanese and draw tightly around 歌舞伎町一番街, excluding adjacent signs/scenery. Watch with the dashboard minimized. The developer image replay returned one “Kabuki-cho Main Street” region. Whole-photo, tiny vertical signs, Auto ambiguity and perspective placement are still open.
4. **Window changes.** Return to Visible application mode with the clear test page. Cover/uncover, move/resize and minimize/restore the browser. Old anchored labels should clear; an active watcher should return fresh labels. Watching off must stay off. A drawn desktop area is fixed and does not follow a moved browser.
5. **One and two monitors.** Try the normal one-monitor workflow first. With two monitors, leave the browser uncovered on one while using another app on the other; repeat with the browser on each monitor. Note display scaling. Keep the whole client on actual display pixels; a gap between monitors is rejected. Do not change Windows settings for this test.

Report PASS / FAIL / NOT RUN, actual source/translation/error, delay, capture mode
and monitor layout. A preview opening is not by itself a translation pass.

Physical Quest 3S / Virtual Desktop / SteamVR readability, opacity, reconnect and
the previously reported false Home scene remain field retests. Audio testing is
on hold. This patch does not supply direct headset-framebuffer capture or an
OpenXR/VDXR/standalone overlay backend.
