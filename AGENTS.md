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
