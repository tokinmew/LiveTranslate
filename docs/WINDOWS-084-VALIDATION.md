# LiveTranslate 0.8.4 — Windows integration and QA

December 21, 2026, America/New_York. **Unsigned, uncommitted, untagged and unpublished.**
The latest user instruction holds signing and publication until explicit approval
of version 0.8.4. Nothing was installed into or run through the ordinary installed
LiveTranslate app. Desktop/browser control and live audio testing remain off.

## Input and integration

- Claude return: `LiveTranslate-0.8.4-Claude-Return-2026-12-15.zip`.
- Original archive SHA-256: `1bafa90ec1beab104da7882c99c80a48a15ad088ef969bed9c888a4d05749a62`.
- Read `START_HERE-CLAUDE.md`, roadmap, changes and test cards before integration.
- The active 253-file source was byte-identical to the frozen 0.8.3 handoff.
  Incoming 0.8.4 had 265 files: 17 changed, 12 added, no deletions.
- Saved a verified pre-integration source ZIP; preserved `.git` and existing work.
  Original updater/signing, audio and native VR implementations were retained.
- Regenerated `LayoutFiles.cs` on Windows before the final build.

## Windows results

| Check | Result |
|---|---|
| `LiveTranslate/scripts/Build.cmd` | PASS with the Windows .NET Framework x64 compiler; OCR helper and dashboard compile |
| `qa/Check-WindowsUI.ps1` | Full final suite PASS, including the new rule/caption-fit checks and compact Settings regression |
| Backend, before reader installation | 548 run, no failures, 3 real-model tests skipped |
| Backend, after installation and recovery regressions | **550 passed, no skips**, 40.211s |
| Actual optional reader installation | PASS: real pinned PyPI download, pinned models and real Microsoft Defender scans |
| Actual saved Tokyo photo + greeting, Japanese and Auto | **4/4 expected sources**, real reader, routing and local translation |
| Two generated Korean rows, Korean and Auto | **4/4 exact Hangul sources**; reader/fallback check, no translation accuracy claim |
| Diff whitespace check | PASS |

The fixture suite creates its own app windows, synthetic messages and pixels.
It does not establish an actual user desktop, natural speech, mixed physical DPI
or headset PASS. Test messages such as “Downloading reviewed…” inside backend
unit logs are mocks; `reader-install-network.log` is the separate real installation.

Final compiled dashboard: **0.8.4.0**, 515,072 bytes.
SHA-256: `3cce983430fdf199307747cc2664b9dca546d6d6a4095c4df770684e1b9f4824`. It was compiled without launching the normal app.
This source tree has no bundled runtime or complete text-model set; that executable
alone is not a standalone installer.

## Windows rejections and corrective changes

1. **First full UI attempt: three provenance assertions rejected.** The old
   `CheckRuntimeUI` expected captions without target details. Updated its exact
   expected labels to include the chosen target while retaining checks for the
   live source label, transcript history, duplicate rejection and clearing.
   The same fixture then passed 29/29 checks.
2. **Compact Settings clipping reproduced.** Added a bounds assertion first;
   the horizontal checkbox row failed because the read-behind option was clipped
   at minimum width. Stacked the options, resized the content row, and added a
   visible screenshot/screen-sharing explanation. The targeted native fixture
   passed all 35 checks, followed by the full final suite.
3. **Model verification recovery.** A file disappearing between stat/open, or
   becoming unreadable, previously raised instead of allowing classic fallback.
   Both new regressions errored before the fix and passed after. Failed reads
   remain retryable; both are included in the 550-test result.
4. **Caption growth over an existing overlap.** The original check allowed
   growth over more of a neighbor when the source already overlapped by one
   pixel. The new regression failed before the fix. Growth now introduces no
   additional covered neighbor pixels; all 17 pure caption-fit checks pass.
5. **Capture exclusion restoration retry.** Removed aggregate cached state
   that could suppress a retry after native restoration failed. Each form's
   actual affinity is inspected on subsequent updates. This is a code-level
   correction; native failure injection and actual behind-window pixels remain
   manual checks.

No Windows compiler rejection remains. Final UI-suite failures: none.

## Accuracy evidence and remaining limits

- The full supplied Tokyo image reads the arch as `歌舞伎町一番街` and produces
  **Kabuki-cho Main Street** under Japanese and Auto. Other detected labels
  include `小松ビル`, `東南` and `劇場通り`; wording such as “Building” drops
  the proper name, so this is not universal semantic accuracy.
- The actual greeting reads both sentences and produces **Hello. / It is a good
  weather today.** under both profiles. This supersedes routing-only evidence
  for these saved-image cases; it does not establish what the live app captured.
- Replay maps saved pixels to a synthetic negative monitor origin, blocks real
  capture/network, reuses local models read-only, and disables audio construction.
  It does not measure real monitor behavior or VRChat performance.
- The optional reader takes a new CJK acceptance route. Classic guards remain
  in its fallback; their unchanged tests do not prove equivalent new-reader
  false-positive protection on every scene or avatar pattern.
- The suspected high-confidence Han guess on Korean input did not reproduce on
  two clear generated rows. It remains an unverified routing risk, not a field
  failure or a demonstrated fix.
- `WDA_EXCLUDEFROMCAPTURE` rules and affinity queries do not prove that every
  capture backend reveals pixels behind the dashboard. Check actual Preview
  with an overlapping dashboard; stop if pixels are black, stale or covered.
- Virtual Desktop desktop streaming before SteamVR starts can still hide the
  dashboard while read-behind is enabled. A51 should check both runtime states;
  disable the option if needed before SteamVR starts.
- Perspective/rotated rendering is still incomplete; vertical/angle metadata
  does not itself orient the caption. Wide glyphs, small signs, natural scenery,
  live performance, A51's exact Home scene, headset opacity and reconnect remain
  human retests. Audio remains on hold.
- Roadmap dates are proposals. They do not end the audio hold or waive the rule
  that 1.0 requires all originally intended features working with minimal bugs.

## What Tokin tests next

Do these after an approved 0.8.4 install or an explicitly chosen prepared local
run; the installed app has not been updated by this task.

1. Confirm version and install the optional text reader through Language files.
2. On one monitor, compare **LiveTranslate Preview** with the visible greeting
   and verify the target outline. Another monitor may remain connected.
3. Sign → greeting → English → clear with Watch off, then on; leave the dashboard
   over part of the source while read-behind is enabled. Check accepted source,
   English, overlay placement and clearing. Record the first reproducible failure.
4. Read the full Tokyo photo with Japanese, then Auto; check the arch. Check the
   kanji-only preference separately when no kana provides context.
5. Check both Window options at minimum Settings width, then repeat target/outline
   placement on the second display and after move/minimize/restore.

## A51's next available evening

After Tokin's PC positive path works: typed text → native SteamVR caption first;
opacity 0/50/100 and reconnect; VRChat PC-view Preview and a real Japanese sign;
the exact Home scene for one minute; dashboard visibility in Virtual Desktop
before and after SteamVR starts. Anything not reached stays NOT RUN. Audio off.

Detailed cards: `docs/SCREEN-084-TESTS.md`. Preserve all prior human results and
uncompleted assertions; developer checks do not close those cards.

## Publication hold

No signer/key access, signature, commit, push, tag or GitHub publication occurred.
An unsigned cumulative update is staged locally in
`outputs/LiveTranslate-0.8.4-unsigned-update`; every packaged record was checked
against the current working source. It is not an installable public update.
A real signed upgrade,
Defender/rollback/retry transaction and anonymous public delivery must still be
verified after 0.8.4 publication approval. Existing published releases remain
untouched. The public release observed earlier this session was 0.8.2.
