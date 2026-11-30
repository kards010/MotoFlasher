# MotoFlasher by Kards v1.2.3-dev.11 — Experimental Windows prerelease

**Release status:** Prepared for maintainer review; **not published** until the licensing/redistribution gate in [LICENSING.md](LICENSING.md) and Windows smoke testing are cleared. This is a development prerelease, not a stable firmware utility.

**Source/build commit:** Pending dev.11 build verification.  
**GitHub Actions:** Pending dev.11 build verification.  
**Validated automated checks:** v1.2.3-dev.10 passed 73 offline tests and built successfully; dev.11 CI pending.  
**Binary status:** Unsigned Windows EXE; GitHub Actions artifacts are temporary and are not a permanent release asset.

## Fixes in v1.2.3-dev.6–dev.11

- Dev.11 fixes **Reboot Bootloader** toolbar and Device menu while Android is connected over ADB; it routes to a separately confirmed `adb reboot bootloader` action instead of silently refusing a Fastboot-only command.
- Dev.10 removes the repeated Fastboot refresh popup in Android (ADB) mode, adds a persistent connection hint and a separately confirmed Enter Fastboot (ADB) action. No pending lock or flash action is ever replayed after the transition.
- Dev.9 corrects the misleading message when `fastboot devices` returns exit 0 with no Fastboot device: the app reports Android ADB mode if detected and no longer repeatedly says it is trying an alternative tool.
- Dev.8 fixes stale Fastboot GUI detection with a read-only refresh and optional verified C:/adb/fastboot.exe fallback. Device lock state is not confused with the connection state; locked devices remain ineligible for live flashing.
- Flash-only Dry-Run no longer disables the manual locking workflow. The checkbox is explicitly labeled **Flash Dry-Run Only**; the separate Manual Lock action requires typing `LOCK BOOTLOADER` and warns it sends a REAL command regardless of the flash simulation setting. Already-locked devices receive a no-op status.
- Only detected MediaTek processors are excluded from manual locking. Identified non-MediaTek processors and unrecognized processors are not excluded by the chipset filter; **unrecognized does not mean safe or non-MediaTek** and gets a separate warning.

## What's new since v1.2.2

- Experimental reference China-to-Global and original-China restoration for the studied Legion Y70 2026 XT2611-1 using exact pinned Android 17 firmware XML profiles.
- Exact already-Global `A171WWH.15-43` full XML reflash profile, including a tightly scoped `avr` Fastboot product vs `avr_g` XML model exception.
- **Manual bootloader lock:** developer build allows user-directed `oem lock` and `flashing lock` for devices without regional, CID, build, rollback or flash-history authorization. Detected MediaTek chips remain blocked; unidentified processors receive an extra risk warning; a single Fastboot target and typed confirmation remain mandatory. **This significantly increases brick risk.**
- **Verify Locked Boot (ADB):** read-only report of Android boot completion, locked flag, Verified Boot color, firmware fingerprint, carrier and active slot. Reports are saved locally without serial numbers or IMEIs.
- More explicit experimental confirmations, fixed Fastboot device targeting, reference-image hash checks, MD5 validation, rollback-warning handling and super-partition capacity checks during eligible flashing workflows.

## Hardware evidence — single-device report

On 2026-11-28, one tester reported successful full Global XML flashing using MotoFlasher v1.2.3-dev.4. The tester then **manually** issued `fastboot oem lock` in Windows CMD (the app did not lock the device). The device booted the Global Android 17 `A171WWH.15-43` build with `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`, `ro.carrier=teleu`. All nine reported functionality checks passed: calls, SIM/mobile data, Wi-Fi/Bluetooth, both cameras, biometrics, GPS, Google services, charging/audio/microphone and general stability.

**Not tested:** OTA installations, slot B locked boot, recovery from a failed locked boot, other units/CIDs, other ROM builds and cross-device compatibility. One successful sample does not establish manufacturer approval or broadly safe relocking.

## Important risks

- Firmware flashing can erase all data and permanently damage a device. Relocking a bootloader on incompatible or modified firmware can permanently prevent booting and ordinary recovery.
- The studied XT2611-1 China hardware CID `0x000B` differs from the Global firmware manifest CID `0x0032`.
- In dev.5, **Qualcomm manual lock deliberately does not check firmware compatibility**. The user bears responsibility for verifying image authenticity, trusted boot chain, rollback, backup and recovery support before using this feature. **Do not relock on incomplete, mixed or modified firmware.**
- No bundled firmware, drivers or Android platform tools. OTA and MediaTek cross-region flashing/locking are not validated.

## Proposed prerelease publication

Release tag: `v1.2.3-dev.11`  
Release title: `MotoFlasher by Kards v1.2.3-dev.11 (Experimental Prerelease)`  
Prerelease: **Yes**; Latest stable: **No**  
Target: dev.11 commit once GitHub Actions confirms its checks.

After clearing the licensing/attribution requirements and locally smoke-testing the EXE, attach `MotoFlasher_by_Kards.exe`, `SHA256SUMS.txt` and the relevant third-party redistribution notices. Use the successful dev.11 Actions build after its completion and compare EXE SHA-256 to the checksum file before upload. Do not substitute the old dev.5 binary. Do not include user logs, device identifiers, proprietary firmware or unlock keys.

**Maintainer release gate:** confirm rights to original source/derivatives and each distributed binary component, required notices and dependency licensing, Windows runtime smoke test, and the final release assets' checksums. See [LICENSING.md](LICENSING.md) and [PUBLISHING.md](PUBLISHING.md).
