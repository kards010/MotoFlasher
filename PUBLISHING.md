# MotoFlasher v1.2.3-beta.1 — maintainer publication checklist

**Status:** Prepared experimental beta *candidate*, not yet published as a GitHub Release. The old published `v1.2.2` prerelease remains the latest public release.

**Release gate:** [LICENSING.md](LICENSING.md) still flags unresolved original MotoFlashPro-derived source provenance, distribution permission, third-party notices, and logo rights. **Do not publish source or binary release assets until the maintainer has reviewed and cleared these rights.** Also verify required Python, Tcl/Tk and PyInstaller notices and file licenses.

1. Review the exact one-handset evidence and limitations in [COMPATIBILITY.md](COMPATIBILITY.md) and [RELEASE_NOTES.md](RELEASE_NOTES.md). This is NOT a universal Lenovo/Motorola flashing approval. Some manual lock paths skip firmware compatibility checks and may brick devices.
2. Confirm all redistribution permissions; add a LICENSE/NOTICE package only if justified by those permissions. Do not include proprietary firmware, third-party drivers/platform-tools, personal logs, device identifiers, unlock keys or unlicensed icons.
3. Run GitHub Actions `Windows build and offline tests` on the `1.2.3-beta.1` source commit. Confirm 76 automated offline tests, Windows EXE build, checksum generation and verification all pass.
4. Download the workflow's `MotoFlasher-Windows-x64` ZIP. Extract `MotoFlasher_by_Kards.exe` and `SHA256SUMS.txt`. Check with Windows `certutil -hashfile MotoFlasher_by_Kards.exe SHA256`.
5. Smoke-test the actual EXE on Windows: startup; Fastboot detection and ADB detection; mode-aware Reboot Bootloader confirmation; dry-run plan without writes; lock button confirmation with **cancel**, not an unnecessary real lock; MD5 checks; local logs and read-only verification. The dev.11 live China conversion and lock success do **not** replace smoke testing the repackaged beta EXE.
6. After all gates are cleared, go to https://github.com/kards010/MotoFlasher/releases/new and create unused tag `v1.2.3-beta.1` against the **exact tested beta commit**. Title: `MotoFlasher by Kards v1.2.3-beta.1 (Experimental Beta)`. Select **Set as a pre-release**. Use the public sections of RELEASE_NOTES.md, attach the tested EXE, checksum and all notices. Confirm release checksum, tag and asset access after publishing.
7. Track first beta feedback per device SKU, XML build, region, chipset, bootloader state, Android boot status and required pass/fail outcomes. Remove serials/IMEIs/UIDs from shared logs.

The repository workflow deliberately uses `contents: read` and does **not** publish releases automatically. Downloadable Actions artifacts expire; they are not a substitute for a public GitHub Release.
