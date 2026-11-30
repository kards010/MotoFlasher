# Changelog

## 1.2.3-beta.1 — Hardware-validated experimental beta candidate (not publicly released)

- Brand the tested dev.11 source as `1.2.3-beta.1` with no behavior changes to flashing or bootloader commands. All 76 pre-beta offline tests passed on dev.11; beta candidate CI must also pass.
- Record one XT2611-1 global-to-China Android 17 (`A171WWH.42-35-16`) restoration via the app, 51/51 image MD5 preview checks, completed full XML operation sequence, successful in-app `fastboot oem lock`, post-lock ADB boot and original China bootloader, plus user-confirmed `ro.boot.flash.locked=1`, Verified Boot `green`, carrier `retcn`.
- Preserve separate earlier Global (`A171WWH.15-43`) locked green boot and nine reported functional PASS results. China functional tests, OTA, slot B, other CID/builds, MediaTek and recovery remain unverified. Some relock paths deliberately do not verify firmware compatibility; this can permanently brick a device.
- **No GitHub Release or permanent binary release asset is published by this commit.** Require maintainer redistribution-rights clearance, attribution notices and local Windows smoke testing before publishing.


## 1.2.3-dev.11 — Reboot Bootloader works from Android ADB (unreleased)

- Fix toolbar **Reboot Bootloader** and Device menu **Reboot to Bootloader** calling Fastboot-only commands while the phone is in Android ADB mode. Both now route to the existing explicit ADB confirmation and fresh authorized single-device verification, or use Fastboot reboot when already in bootloader mode.
- Never queue a reboot across modes, automatically unlock, lock, flash or erase. Add mode-routing regression tests.

## 1.2.3-dev.10 — No repeated Fastboot modal; explicit Android-to-bootloader navigation (unreleased)

- Remove repeated “Fastboot detection refresh started” modal when Section 3 Fastboot commands are invoked from Android ADB mode. Show a persistent, mode-aware hint and a nonmodal log entry instead. Only a stale OFFLINE state schedules a read-only refresh; nothing is queued for execution.
- Add optional **Enter Fastboot (ADB)...** button with user confirmation and fresh single authorized ADB target verification; sends only `adb reboot bootloader`, never a lock or flash command. Keep pre-existing firmware and processor checks for actual writes unchanged.
- Regression tests cover repeated ADB clicks without refresh/popups, mode hints, confirmation cancellation, and rejection of multiple/unauthorized ADB targets.

## 1.2.3-dev.9 — Clear Android-versus-Fastboot mode reporting (unreleased)

- Treat `fastboot devices` returning exit code 0 with no listed device as a normal empty result, not an error. Suppress the repeated misleading `Trying another known tool if installed` message.
- Once an authorized ADB device is found, explain that Android mode is active and Fastboot is expected to show no device. Report a no-device warning only if neither Fastboot nor authorized ADB can find one. No lock, unlock, flash or reboot is issued for detection.
- Add offline regression coverage for empty Fastboot output and ADB-mode detection; no physical phone modification or unlocking.

## 1.2.3-dev.8 — Windows Fastboot detection recovery (unreleased)

- Treat an outdated OFFLINE/ADB GUI cache as a signal to start a **read-only refresh**, not a definitive no-device failure. Users retry the selected action after a new FASTBOOT detection; no writes are queued or executed during recovery.
- Probe the configured Fastboot executable first, then the known working `C:/adb/fastboot.exe` if available; never choose from ambiguous multi-device lists. Recheck if a user changes the executable, and normalize duplicate/mixed-case device output.
- Show connected **LOCKED** Fastboot devices without confusing lock state with connection state. Do not permit live firmware flashing on a locked device. Add offline regression tests.

## 1.2.3-dev.7 — MediaTek-only processor exclusion in manual lock (unreleased)

- Remove the requirement that the device be positively identified as Qualcomm. **Detected MediaTek** (including MTK, Dimensity, Helio and Kompanio) remains blocked; unknown/other processors are not automatically blocked, but receive an explicit processor-uncertainty warning before manual confirmation.
- Retain exact manual-command selection, bootloader Fastboot targeting, an already-locked no-op, and typed irreversible-risk confirmation. Firmware/region/CID/rollback/session checks remain outside the manual lock path. Flash Dry-Run does not block Manual Lock. No hardware locking performed in CI.

## 1.2.3-dev.6 — Manual lock independent of flash Dry-Run (unreleased)

- Fix default-on Flash Dry-Run wrongly blocking Section 3 manual `oem lock`. Rename checkbox to **Flash Dry-Run Only** and make confirmation explicitly warn that Manual Lock is REAL and independent of simulation.
- Keep explicit typed confirmation, unique Fastboot target, bootloader mode, MediaTek/unknown chipset exclusion, and already-locked no-op. No automatic locking, flashing, data erase, reboot or retry.
- Regression test that flash dry-run does not block opening the manual lock check, while no command is sent without confirmation. On-device locking was **not** retested; one user-confirmed locked green Global boot remains the sole hardware report.

## 1.2.3-dev.5 — Manual Qualcomm relock and read-only verification (unreleased)

- Manual lock no longer checks firmware region, original carrier, CID, build fingerprint, RIL, super partition, prior flash, or an ADB boot receipt. It excludes MediaTek/unknown chipset, requires bootloader Fastboot and one selected device, and retains typed risk confirmation. No automatic lock/reboot/erase/retry; **increased brick risk** compared with earlier development builds.
- Add a read-only authorized-ADB locked-boot report for boot_completed, locked state, Verified Boot color, reference Global fingerprint, carrier and slot. Save sanitized local report without personal device identifiers.
- Document a 2026-11-28 user-reported XT2611-1 locked green Global boot and all nine function checks passed; OTA, slot B and other devices remain unverified. Add offline tests.

## 1.2.3-dev.4 — Exact already-Global AVR stock reflashing (unreleased)

- Recognize Fastboot product `avr` versus XML phone_model `avr_g` only for the pinned A171WWH.15-43 full Global XML on an already-Global XT2611-1. Verify exact source build, Global bootloader, teleu, unlocked Qualcomm identity, PRC radio, rollback telemetry, 20 GiB super, enforcing verity, normal vbmeta, and all reference files. Recheck freshly before writing.
- Add a separate experimental full Global reflash confirmation and tests. No broad product mismatch bypass, no automatic relock, no protection against unverified locked-boot manufacturer trust.

## 1.2.3-dev.3 — Fresh-ADB Global relock screening (unreleased)

- Accept an exact Global Android 17 boot observation from fresh authorized ADB after application restart, without requiring a same-session flash record. ADB does not attest completed flashing or safe locked boot.
- Retain fresh Fastboot CID/SKU/build/verity, rollback RIL 5/5, 20 GiB super, boot slot, and explicit high-risk confirmation. Incomplete live flashing within a session remains blocked. No automatic relock, erase, reboot, or retry; Windows hardware testing is pending.

## 1.2.3-dev.2 — Experimental exact-reference Global relock (unreleased)

- Add manual oem lock for the exact completed AVR Global conversion only, with same-session ADB boot evidence, matching active slot, fresh identity, enforcing verity, rollback telemetry and super capacity checks.
- Require explicit high-risk confirmation and independent manufacturer trust and both-slot compatibility checks. No automatic relock. MediaTek and other non-original-region relocks remain blocked. No hardware validation claimed.


## 1.2.3-dev — Experimental AVR regional conversion (unreleased)

- Add exact-reference China-to-Global profile for A171WWH.15-43, 52 operations / 40 images, with seven pinned image hashes, source identity, rollback screening, full MD5 checks, sparse structure bounds, and post-GPT 20 GiB capacity check.
- Cap super transfer size using Fastboot -S 256 MiB. Stop on regional rollback warnings. No automatic reboot or relock; block converted PRC AVR relock even after carrier changes.
- Live compatibility remains unverified; CID, regional bootloader and radio differences remain risks.

## 1.2.3-dev — Original-China AVR restoration and manual stock relock (unreleased)

- Add narrow experimental full-stock return-to-China profile for the reference XT2611-1 512 GB build; pin manifest and six critical hashes, retain full XML MD5 and fresh RIL checks.
- Record same-session full completion, require observed Android boot/retcn and fresh original identity/verity before manual relock; never auto-lock. Detect rollback warnings even with OKAY.
- Retain MediaTek and non-original-region relock restrictions. No hardware validation claimed.


- Add explicit, manually confirmed original-region Qualcomm relock option, with fresh identity and mode checks. No automatic erase, reboot or retry.
- Block MediaTek, unknown hardware/identity, conflicting carrier/SKU/CID/product and live flash attempts in the same session. Manufacturer approval, installed stock and rollback compatibility must be independently verified.
- Add offline tests and development-branch Windows CI.

## 1.2.2 — Full XML / renamed revision

- Renamed the entry point and tests to `motoflasher.py` and `test_motoflasher.py`.
- Recognize additional manufacturer-defined XML cleanup operations in stock and legacy modes; recognition is not a safety guarantee.
- Restore the masked unlock-data field, automatic MD5 checks, queue filtering, file sizes, plan export, and improved carrier hints.
- Preserve device and queue state during refresh/reconnect; add RIL, super capacity, SKU and battery-voltage telemetry.
- Retain dry-run default, fixed targeting, compatibility checks and blocked automatic relocking.
- GitHub preparation adds documentation and Windows CI packaging; no flashing logic changes.

## 1.2.1

- Device refresh scheduling and queued read-only commands; destructive commands are not queued.

## 1.2

- Restore experimental legacy Safe Skip and selectable vbmeta options; improve lock-state recognition.

## 1.1

- Improve image parsing, checksum validation, command execution, device targeting and failure reporting.

## 1.0

- Initial Tkinter application with XML-driven firmware queue, device utilities and live console.
