# LiveTranslate release policy

- Publish app updates only to the **public** `tokinmew/LiveTranslate` GitHub repository. Do not create or publish private releases.
- The in-app updater uses that repository's published stable release without credentials. Do not add local-manifest choices, custom update servers, bundled feeds, or fallback to a cached local release.
- Keep the signed manifest and package used internally by GitHub Releases. Preserve the existing verification key, signature checks, source-tag verification, hashes, Defender scan, and recoverable installation.
- A source push alone does not deliver an app update. Ship changed app code under a new version, push its matching source tag, and publish the assets signed by the existing owner-controlled release key. Never overwrite a published tag or release asset.
- Keep credentials, private signing keys, runtime, model weights, and user data out of Git. If the existing signer is unavailable, prepare and test the source and unsigned candidate, then report that signing is pending.

## Versioning

- Stay in 0.8.x while the working prototype is incomplete, including substantial unresolved changes. Increment only the final number for these builds.
- Reserve 0.9.x for final revisions of an already working prototype toward the final product.
- Reserve 1.0 exclusively for the full release: all original intended ideas must be implemented and working with minimal bugs. No exceptions. Do not use 1.0 for a preview, partial prototype, or milestone with unfinished intended features.
- Preserve historical migration identifiers and runtime-format markers; those numbers are not the current application release version.

## Current testing workflow (2026-12-14)

- Tokin has stopped computer use. Do not control desktop apps or browser windows. Continue source work, compilation and file-based automated checks without manipulating his open applications.
- End each work update with a short, concrete manual test list for Tokin, linking a longer test card when needed. Keep developer checks separate from actual PC/headset passes.
- Leave audio testing on hold. Avoid Task Manager, Windows settings, protected folders and operating-system configuration changes.
- Tokin explicitly authorized publishing 0.8.2 publicly for in-app updating on 2026-12-14. Commit, push, tag and sign that release through the existing verified updater. Keep manual PC/headset checks marked pending. Do not control or upgrade the installed app; Tokin will install through the updater.
- A later 0.8.3 correction is prepared locally. Automatic approval review rejected signing it because the explicit release approval covered 0.8.2 only. Do not sign or publish 0.8.3, or work around that rejection, until Tokin explicitly approves the new version. Unaffected source work, file-based checks and unsigned preparation are allowed.
- 2026-12-15: Claude reviewed the 0.8.3 work and prepared **0.8.4** on top of it (see `docs/CLAUDE-0.8.4-CHANGES.md` and `docs/SCREEN-084-TESTS.md`). It is unsigned, untagged and unpublished, and it replaces the 0.8.3 candidate rather than following it. The same rule applies: do not sign or publish 0.8.4 until Tokin explicitly approves that version. The changes were verified with file-based tests, saved screenshots and a Mono compile only; no Windows GUI, headset or signed-update run has been made. Before a release build on Windows, run `python tools/build_layout_sources.py` once so `ui/LayoutFiles.cs` is regenerated natively, then the normal `qa/Check-WindowsUI.ps1` and backend test suite.

- 2026-12-21: Claude 0.8.4 was integrated and validated with the Windows build, full `qa/Check-WindowsUI.ps1`, 550 backend tests including real reader models, and saved-image replays. See `docs/WINDOWS-084-VALIDATION.md`. The latest user instruction authorizes these fixture checks but holds signing and publication until explicit approval of **0.8.4**. Do not treat this QA result as release approval or a human/headset PASS.

- 2026-12-22: Tokin explicitly authorized **push 0.8.4** after reviewing the Windows QA results. This supersedes the earlier 0.8.4 publication hold. Sign with the existing original key, verify the real signed upgrade in a disposable copy, commit the checked sources, push public main plus matching v0.8.4 atomically, publish the verified stable assets and confirm anonymous updater delivery. Do not upgrade/control the installed app or mark pending PC/headset cards passed. Audio stays on hold.
