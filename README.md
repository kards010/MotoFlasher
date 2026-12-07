# MotoFlasher by Kards

**v1.2.3-beta.1 · Windows x64 · Experimental beta candidate (public release pending)**

An independent Windows firmware management utility designed for Motorola smartphones and selected Lenovo smartphones using Motorola-compatible Fastboot XML firmware packages. Built with Python and Tkinter. Developed as a community project by Kards, with AI-assisted development.

> [!WARNING]
> Firmware flashing may erase all data or permanently damage a device. Back up your data, charge the phone, and obtain the exact manufacturer recovery firmware before use. Universal compatibility and anti-brick protection are not established. Dry-Run is enabled by default. Do not use this beta to bypass a device's security restrictions.

> **Device support:** Not a universal Lenovo or Motorola flasher. A compatible firmware format is not proof that a particular device or build can be flashed safely. See the [device compatibility guide](COMPATIBILITY.md) before use.

## User guide

**New to MotoFlasher?** Start with the [MotoFlasher v1.2.3-beta.1 User Guide](USER_GUIDE.md). It covers installation and SHA-256 verification, Android ADB versus Fastboot modes, each GUI section, firmware XML loading, the **safe Flash Dry-Run Only** preview, logs, and high-risk bootloader controls. Read the [compatibility limitations](COMPATIBILITY.md) before considering any firmware write.

## Features

- ADB/Fastboot detection, device telemetry, and read-only diagnostic commands.
- Motorola `flashfile.xml` and `servicefile.xml` execution queue with selectable steps, filters, and plan export.
- Background MD5 checks, file-size reporting, and preflight validation.
- Live command logging, fixed device targeting, and stop-on-failure handling.
- Device rollback-index telemetry where `oem read_sv` is supported.
- Official bootloader unlock workflow, masked unlock data, and carrier configuration tools.
- Experimental legacy downgrade planning with selectable GPT/bootloader and vbmeta handling. This is not verified anti-rollback protection.

## Fastboot detection and locked-state troubleshooting (beta.1)

**v1.2.3-dev.11 makes both the toolbar **Reboot Bootloader** button and the Device menu **Reboot to Bootloader** item context-aware: from Android ADB they invoke the separately confirmed, single-device `adb reboot bootloader` flow; from Fastboot they use targeted `fastboot reboot-bootloader`. Neither queues a lock, unlock, flash or reboot across a device-state change. The existing **Enter Fastboot (ADB)...** button remains available.

**v1.2.3-dev.10 fixes the repeated “Fastboot detection refresh started” popup.** A device already in Android (ADB) stays in Android mode when you press a Fastboot-only action; the app now displays a nonmodal connection hint instead of repeatedly refreshing or interrupting you. Section 3 has an explicit **Enter Fastboot (ADB)...** button: after user confirmation and unique authorized ADB target verification, it sends only `adb reboot bootloader`. It NEVER automatically locks, unlocks, erases, flashes or queues a pending lock request. The manual lock action is available only after a fresh FASTBOOT connection is shown. If the bootloader reports LOCKED, sending another lock command is unnecessary.

MotoFlasher now distinguishes a **stale GUI connection state** from a missing Windows Fastboot device. In dev.9, a successful but empty `fastboot devices` result is not reported as an error; after checking ADB, the app explains that the phone is in Android mode. The repeated misleading `Trying another known tool if installed` line is removed. When Section 3 or a read command is clicked while the GUI is OFFLINE/ADB, it starts a **read-only device refresh** and asks the user to retry after the strip shows FASTBOOT; it does not queue or execute the original action. Detection probes the selected Fastboot executable and, only if it sees no device, the known `C:/adb/fastboot.exe` when installed. A successful single-device fallback becomes the selected tool for the current session. More than one detected Fastboot device always cancels selection. Changing the selected Fastboot executable also requires a fresh read-only refresh.

A phone that is `flashing_locked:SDP` is **connected in Fastboot but LOCKED**. This is not a USB error and is not permission to flash. Live flashing still requires a verified unlocked state, and the application must not bypass this restriction. Use the supported device unlock process and back up data before any firmware write. The successful locked green Global boot on one XT2611-1 does not imply the phone can be flashed while locked.

## Getting started

### Portable Windows build

**v1.2.3-beta.1 is a candidate, not a published public release.** A successful GitHub Actions run on the beta commit produces the Windows x64 EXE and matching `SHA256SUMS.txt` in a short-lived workflow artifact. See [Windows build and offline tests](https://github.com/kards010/MotoFlasher/actions/workflows/windows-build.yml). The existing published [v1.2.2 prerelease](https://github.com/kards010/MotoFlasher/releases/tag/v1.2.2) is an older build and does not contain the beta.1 changes. The beta binary is unsigned. **Publishing beta.1 as an attached GitHub Release remains conditional on rights/attribution checks in [LICENSING.md](LICENSING.md) and a Windows EXE smoke test.**

Install [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) and the [Motorola USB drivers](https://en-us.support.motorola.com/app/usb-drivers) separately. Extract the tools to a trusted directory and select the Fastboot executable in the app if it is not on PATH.

### Verify the executable (SHA-256)

Download `MotoFlasher_by_Kards.exe` and `SHA256SUMS.txt` from the same official release. In PowerShell, open the download folder and run:

```powershell
$expected = ((Get-Content .\SHA256SUMS.txt -Raw).Trim() -split '\s+')[0]
$actual = (Get-FileHash .\MotoFlasher_by_Kards.exe -Algorithm SHA256).Hash.ToLowerInvariant()
if ($expected -ceq $actual) { 'SHA-256 MATCH' } else { throw 'SHA-256 MISMATCH — do not run' }
```

SHA-256 detects changes relative to the published checksum. It is not encryption, antivirus protection, or a substitute for a trusted publisher signature.

### Run from source

Use Python 3.10 or later with Tcl/Tk. Python 3.13 x64 is the selected CI build environment.

```bat
python -m unittest -v test_motoflasher
python motoflasher.py
```

### Build locally

```bat
build_exe.bat
```

The batch script runs the offline tests, ensures a compatible PyInstaller is installed, and creates `dist\MotoFlasher_by_Kards.exe`. The build works without custom icon/logo files. Alternatively install build dependencies with `python -m pip install -r requirements-dev.txt`.

### First use

1. Connect one supported device and refresh device information.
2. Select a trusted, extracted, exact-model stock firmware package and its XML profile.
3. Keep Dry-Run enabled. Review every operation, checksum, and compatibility warning.
4. Only consider live flashing after verifying model/SKU, region, rollback compatibility, recovery options and charge. Stop if compatibility is uncertain.

`servicefile.xml` avoids the selected user-data erase operations, but is not a guarantee of data preservation. Manufacturer cleanup commands and radio bundles may erase configuration even when user data is retained.

## Compatibility and limitations

**Current tested candidate:** `v1.2.3-beta.1` (experimental, not a published GitHub Release). The results below include automated CI and **one** user-tested Lenovo Legion Y70 2026 XT2611-1; they do not certify other handsets or firmware variants.

| Item | Status |
| --- | --- |
| Offline unit tests (current beta source) | **PASS — 76 tests** in [beta.1 Windows CI](https://github.com/kards010/MotoFlasher/actions/runs/46355586029). |
| Windows x64 build | **PASS —** EXE compiled, `SHA256SUMS.txt` generated and verified in [beta.1 CI](https://github.com/kards010/MotoFlasher/actions/runs/46355586029). [Candidate artifact](https://github.com/kards010/MotoFlasher/actions/runs/46355586029/artifacts/15348506557) is temporary; **beta.1 is not yet a public release**. |
| Physical-device flashing | **PASS on one XT2611-1 only —** China Android 17 → Global Android 17, exact Global reflash, and Global Android 17 → original China Android 17 restoration were reported successful. No general device support established. |
| Lenovo Legion Y70 2026 (XT2611-1) | **Single-device hardware-tested** on the studied PRC / CID `0x000B` / 512 GB handset, not all units or CIDs. Global `A171WWH.15-43` booted locked with Verified Boot `green` and 9/9 reported functional checks passed. |
| Global Android 17 → China Android 17 restoration | **PASS on the same handset —** `A171WWH.42-35-16` reference XML completed (63 operations; 51/51 image MD5 preview matches), carrier `retcn` configured, **in-app** `oem lock` returned `OKAY`, and post-lock Android reported `ro.boot.flash.locked=1`, Verified Boot `green`, carrier `retcn`. China-ROM functional checklist not yet completed. |
| Android 17 China → Android 16 Global conversion | **Not verified.** Studied builds have a known rollback conflict; the validated Global conversion was **Android 17 → Android 17**, not Android 16. |
| OTA updates, alternate slot and failed-relock recovery | **Not verified** on the tested device; successful boot on slot A does not prove slot B or future OTA safety. |
| Other Motorola/Lenovo models | **Not hardware-validated** by beta.1; see [compatibility guide](COMPATIBILITY.md). |
| EDL/QFIL/QPST, MediaTek scatter, Unisoc PAC and OTA payload | **Unsupported flashing formats.** MediaTek manual bootloader locking is disabled when the chipset is identified as MediaTek. |

**Important limitations:** RIL telemetry is diagnostic, not a complete anti-rollback safety check, and patch dates are not rollback counters. Flashing requires an unlocked bootloader and exact applicable preflight; model/region exceptions are narrowly scoped to reference builds. XML MD5 checks do not authenticate firmware origin. **Automatic relocking is disabled.** The separate **manual** bootloader lock action deliberately does **not** enforce firmware region, CID, rollback or completed-flash history; detected MediaTek processors are blocked, but unknown processors receive a warning rather than a definitive exclusion. A lock option being available does **not** mean firmware is safe to lock. Incompatible or mixed images can permanently brick a phone. See [compatibility guide](COMPATIBILITY.md) and [beta release notes](RELEASE_NOTES.md).

## Android ADB detection troubleshooting (development update)

ADB detection now uses a separate **authorized-device probe** after Fastboot detection. It recognizes ADB `device`, `unauthorized`, and `offline` states, refuses ambiguous multiple-device selections, and can try the existing `C:/adb/adb.exe` if the initially configured ADB executable finds no authorized device. A detected fallback executable is used for subsequent targeted ADB commands. No automatic reboot, flash, unlock or lock is performed by refresh.

If Android is running, enable USB debugging, unlock the screen, accept the computer's authorization prompt, and click **Refresh Device**. In Windows CMD, `adb devices` should show exactly one device with state `device`. If it shows `unauthorized`, authorize it on the phone. If it shows `offline`, reconnect USB and retry. In Fastboot mode, ADB detection is normally unavailable: use `fastboot devices` instead. For an ADB executable installed elsewhere, place Platform-Tools on Windows PATH or in one of the app's recognized paths.

This is a **code change with automated regression tests**, not yet verified on the reported handset. Report a sanitized console log if detection still fails.

## Storage-variant support and limitations (development update)

MotoFlasher now **recognizes and displays UFS storage capacity** (for example, 128 GB, 256 GB, 512 GB and 1 TB) when the Fastboot device reports it. The Fastboot device strip shows **UFS** separately from the **Super** partition size. **256 GB detection is not the same as 256 GB firmware conversion validation.**

- **Normal exact-model Motorola-style stock XML preflight** does not impose a universal 512 GB requirement; model, firmware patch, carrier, image integrity, bootloader state and other checks still apply. The correct manufacturer firmware and GPT/partition layout for *that storage variant* are essential.
- The experimental **XT2611-1 China ↔ Global reference conversion, restoration, and same-Global reflash** profiles remain limited to the **one 512 GB configuration actually studied**. These pinned profiles flash GPT/partition content and assume a specific super partition layout. A 256 GB device must **not** be permitted through by changing a storage label alone.
- On a different UFS size, the app reports the detected capacity and explains why the pinned 512 GB profile cannot be used. A separate, verified partition-layout/firmware profile is needed before enabling live conversion for 256 GB or other capacities.
- This update does **not** establish device compatibility for every storage size or permit new cross-region flashing. Do not assume two capacity variants use the same GPT, super extent, rollback counters or recovery method.

**Read-only data for validating an additional capacity:** `fastboot getvar product`, `fastboot getvar sku`, `fastboot getvar ufs`, `fastboot getvar partition-size:super`, `fastboot getvar cid`, and `fastboot getvar securestate`. Sanitize device IDs before posting logs.

## Known issues and planned fixes (beta.1 source review — 3 December 2026)

**Status:** Documentation of existing code behavior and safety limitations; **not fixes implemented in this beta**. The latest checked Windows workflow passed **76 offline tests**. Passing tests does not establish device compatibility or safe downgrade/relock behavior. There are currently no open issue tickets; the findings below were identified by code inspection.

| Priority | Finding | Current behavior / impact | Planned action |
| --- | --- | --- | --- |
| **Critical** | Manual relocking does not enforce firmware compatibility | **Manual Lock...** allows an explicitly confirmed real lock without checking firmware region, CID, rollback values, signature trust, slot compatibility or prior completed flash. Detected MediaTek CPUs are excluded, but unknown CPUs are not automatically excluded. Incompatible firmware may become permanently unbootable. | Add a conservative, persisted downgrade/rollback-risk state and a compatibility gate before any future manual lock; keep the current risk explicit until fixed. |
| **Critical** | Rollback warnings do not stop all flash modes | During a regular or legacy flashing operation, a bootloader anti-rollback warning can be logged while execution continues when Fastboot returns `OKAY`. The exact experimental **regional China restoration and China-to-Global conversion** sequences are stricter and stop on an identified warning. **`OKAY` is not proof that an older image can boot.** | Make detected rollback conflicts a hard stop in future live workflows, add tests for warning-with-`OKAY` output, and distinguish unknown rollback data from verified compatibility. |
| **High** | Relock after a prior rollback warning lacks a persistent safety block | A warning in a previous flashing operation is not a durable cross-session restriction on separately initiated **Manual Lock...**. | Persist a warning flag and refuse relock until an independently verified, compatible firmware state can be established; design reset/clear rules before implementation. |
| **Medium** | Locked-boot reference message only recognizes the studied Global firmware | **Verify Locked Boot (ADB)** can report booted + locked + `green`, but its *reference-matched* label checks the exact studied **Global Android 17 / teleu** build. The studied **China Android 17 / retcn** build is not currently reported as an exact reference match. This does not negate the reported green boot. | Add a separately labeled China reference match and tests; never imply other builds are certified. |
| **Medium** | Fastboot flash completion is not an Android boot test | `Commands completed` means the scripted commands completed; Android boot, data/radio functions, carrier behavior, OTA and alternate-slot boot still need independent checks. | Provide a post-flash validation checklist/report with clear `FLASH COMPLETE` versus `ANDROID BOOT VERIFIED` states. |
| **Low** | Some older README sections describe earlier development stages | Some descriptions predate the November 2026 single-device hardware validation and could sound like the features were still pending. | Consolidate outdated development language during the next documentation cleanup. |

### Android 17 → Android 16 downgrade research

The separate November 29, 2026 log describes **Global Android 17 → China Android 16** on one XT2611-1. It records **50/50 MD5 checks**, Fastboot `OKAY` responses for the XML writes, and bootloader warnings on `vbmeta_a` and `vbmeta_system_a` for `anti rollback downgrade, 0 vs 5`. The final log entry requests a reboot to Android; **it contains no verified Android 16 boot completion, green Verified Boot, or working-function evidence**.

**This is not a successful downgrade validation.** Do not infer that flashing is safe, bypass rollback checks, or relock the bootloader on that evidence. Android 17 → Android 16 support is **not validated or released** in beta.1.

**Proposed sequencing:** preserve beta.1 as the baseline; fix relock and rollback handling in a follow-up beta; then develop a **read-only Android downgrade compatibility analyzer** (proposed v1.2.4-dev.1) before considering hardware experiments. No new downgrade implementation is included in this README update.

## Manual bootloader locking and verification (v1.2.3-dev.7)

Section 3 provides **Manual Lock...** for a selected Fastboot device. As explicitly requested, **manual locking no longer enforces firmware region, CID, fingerprint, original stock identity, security patch, rollback telemetry, super partition size, ADB boot observation, flash completion receipt, or same-session history**. Supported commands are `oem lock` and `flashing lock`. **Detected MediaTek processors are the only chipset-based lock exclusion.** A processor whose identity is unrecognized is allowed past that processor filter, but the confirmation explicitly warns that unknown does not establish that it is not MediaTek. This increases risk compared with prior builds. Correct bootloader Fastboot mode, one matching connected device, and a typed manual confirmation are still required. **Flash Dry-Run Only applies to flashing, not manual lock.** Selecting Manual Lock always opens a distinct high-risk confirmation and sends a REAL lock command only after the exact phrase is typed. A phone that already reports LOCKED is not locked again. The app never automatically erases, reboots, relocks, or retries. **This is less safe than earlier dev builds and can permanently brick a mismatched or modified device.** A reported successful lock on one exact configuration is not a general safety guarantee.

Section 3 also offers **Verify Locked Boot (ADB)**: with Android booted and ADB authorized, the app reads `sys.boot_completed`, `ro.boot.flash.locked`, `ro.boot.verifiedbootstate`, fingerprint, carrier, and active slot. It writes a private, serial-free local text report under `Logs/LockedBootVerification_*.txt`. This read-only report never locks or changes the phone. A green verified boot and matching Global reference on one boot do not prove other slots or future OTAs will work.

## Experimental original-China restoration (AVR, development only)

A historical November 26, 2026 v1.0 log records Global teleu -> original China retcn, all 63 XML operations, 51 image MD5 checks, 37 super chunks, carrier configuration and an accepted OEM lock. It does not record Android boot. No private log data is published.

The new narrow profile recognizes the exact reference China Android 17 A171WWH.42-35-16 manifest, XT2611-1 / avr / SM8845 / 512 GB UFS / CID 0x000B, explicit unlocked bootloader Fastboot and Global avr_g fingerprint/teleu channel. Use a trusted original factory record, official signed firmware and independent full compatibility checks. Manifest SHA-256, six critical image SHA-256 values, all XML MD5 values, non-older explicit patch, and fresh RIL locations 0 and 2 (<=5) are checked; these do not establish all rollback counters, partition compatibility or manufacturer authenticity.

With the exact full flashfile selected, turn off legacy Safe Skip, use normal vbmeta, review Dry-Run, and only then explicitly confirm RESTORE CN if all independent checks pass. No automatic reboot or lock; apply retcn through Section 4, boot Android, authorize ADB and refresh until the app observes the expected build, carrier and completed boot, then return to Fastboot. Section 3 permits manual oem lock after fresh original-region identity/verity checks and typed confirmation. A failed/incomplete or modified flash, rollback warning during restoration, missing boot evidence, unsupported hardware or non-original region does not qualify. Receipt is session-local, not a persistent attestation or hardware certification. General downgrade mode still exists but cannot qualify for this relock exception. The reverse direction has its own experimental profile below; neither establishes safe hardware operation.

## Experimental exact Global-to-Global AVR stock reflash (unreleased)

On XT2611-1 after the exact Global A171WWH.15-43 booted once, Fastboot still reports product avr while its Global firmware XML says phone_model avr_g. v1.2.3-dev.4 recognizes this mismatch ONLY for the pinned reference Global XML and when fresh unlocked Global-source identity, teleu, AVR Global bootloader, SM8845/512GB/PRC/CID 0x000B, 20 GiB super, RIL 0/2 = 5, enforcing verity, normal vbmeta, all 52 steps, target patch and critical images match. Any other model/package still fails the generic strict product check. This is a full data-wiping rewrite including GPT, bootloader, radio and 26 super chunks, **not required for app relock eligibility**, not hardware-certified, and not a relock safety guarantee. No automatic reboot, lock or retry. Never reflash merely to bypass a relock restriction. If currently locked, flashing is blocked; do not attempt locked-device reflashing.

## Experimental China-to-Global AVR conversion (unreleased)

The exact A171WWH.15-43 Global full flashfile has 52 operations, 40 images and 26 super chunks. The new profile is limited to the studied XT2611-1 / avr / SM8845 / 512 GB / PRC / CID 0x000B on original China A171WWH.42-35-16 with explicit unlocked bootloader Fastboot and RIL 0/2 both 5. It checks the pinned manifest, seven critical SHA-256 values, all XML MD5s, expected target patch, sparse structures and initial super capacity (26 GiB). After the GPT operation it requires the device to report 20 GiB before proceeding; super transfers use AOSP Fastboot -S 256 MiB. A rollback warning or command error stops the regional sequence. No automatic reboot, lock or retry. A failure after GPT has written may leave the device incomplete.

Use only after independent firmware authenticity, hardware, partition, low-level rollback and recovery checks. The Global manifest CID 0x0032 differs from the device CID 0x000B, the regional bootloader is an older build and the radio bundle erases modemst1/2. Matching AVB counters and hashes are not proof of safety; live behavior is untested. Dry-Run remains default. For an independently validated experiment the exact full flashfile requires normal vbmeta, legacy Safe Skip OFF, all operations enabled and typed EXPERIMENTAL GLOBAL confirmation. After command completion, teleu carrier configuration is separate and OTA/network operation is not guaranteed. Remain unlocked unless all independent relock compatibility checks are established. Experimental Global relock accepts an observed ADB boot on the exact Global build, teleu, unlocked state and active slot, including after restarting the app. The new session must refresh the phone while Android is running; the ADB observation is temporary and is NOT proof that flashing completed, that the manufacturer trusts this region/CID, or that both boot slots are intact. A flash attempted and left incomplete in the CURRENT app session cannot qualify by merely observing a boot. The exact-reference RIL, super and boot identity checks remain available as independent diagnostics for cautious users, but dev.7 manual locking no longer requires them, nor the ADB flash receipt. Choose oem lock and type LOCK BOOTLOADER only after personally checking manufacturer trust, compatible stock firmware, rollback safety and recovery access. No automatic locking, erase, reboot or retry. A successful unlocked boot does not establish safe locked boot. A restart loses prior boot observations; run Verify Locked Boot (ADB) on Android after a user-directed lock to capture current state. Use the original-China restoration profile to return to factory stock only if independently compatible.

## Beta.1 hardware validation record — 30 November 2026

**Single-user, single-handset validation:** Lenovo Legion Y70 2026, XT2611-1, Qualcomm SM8845, China PRC hardware CID `0x000B`, UFS 512 GB. These are not generalized compatibility claims.

- **Global Android 17 (`A171WWH.15-43`, `avr_g`, carrier `teleu`):** Complete regional flash and later exact Global reflash reported successful. On 2026-11-28, the tester manually issued `fastboot oem lock` outside MotoFlasher; Android booted with `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`. All **nine** reported functional tests passed (calls, SIM/data, wireless, cameras, biometrics, GPS, Google services, charging/audio, and normal-use stability).
- **Return to China Android 17 (`A171WWH.42-35-16`, `avr_cn`, carrier `retcn`):** On 2026-11-30, MotoFlasher v1.2.3-dev.11 loaded 63 XML steps, reported **51/51** image MD5 preview checks, ran the full restoration sequence without reported command failures, applied `retcn`, and **issued `fastboot oem lock` inside the app**. The bootloader replied `Bootloader is now locked` and `OKAY`. After the lock, the device was observed online via ADB and subsequently reported original `avr_cn` bootloader, `flashing_locked:SDP`, and `verity-state: enforcing (0)`. The tester separately queried Android and confirmed `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`, and `ro.carrier=retcn`. **The China-ROM nine-function checklist has not yet been repeated.**
- The China restoration log shows the lock occurring **before an independently recorded Android test boot** for that restoration. The resulting boot succeeded, but the beta must not interpret this ordering as a safe general relock sequence.

**Still unverified:** OTA download/install, slot B locked boot, manufacturer trust for other CID/build combinations, recovery after an unsuccessful relock, other Motorola/Lenovo phones, and all MediaTek cross-region flows. No unlock keys, serial numbers, IMEIs, individual log files or proprietary firmware are distributed. No automatic lock is performed by MotoFlasher.

## Single-device hardware test record — 28 November 2026

User-reported hands-on validation of **one** Lenovo Legion Y70 2026 XT2611-1, China hardware PRC / CID 0x000B, Global Android 17 `A171WWH.15-43`, carrier `teleu`:

- Complete China-to-Global reference XML flash executed successfully, and a later exact-Global reflash completed successfully in MotoFlasher v1.2.3-dev.4.
- User manually issued `fastboot oem lock` in Windows CMD; phone returned `Bootloader is now locked` and `OKAY`. The app did **not** initiate this command.
- User subsequently observed Android `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`, exact `motorola/avr_g/avr:17/A171WWH.15-43/df80dd-0d84a8:user/release-keys`, and `ro.carrier=teleu`.
- All nine user-reported functional tests passed: calls; SIM/mobile data; Wi-Fi/Bluetooth; both cameras; biometrics; GPS; Play services; charging/audio/microphone; and ordinary-use stability.
- **Not tested:** OTA installation, slot B locked boot, recovery from an unsuccessful locked boot, factory policy for other CIDs, or other devices/builds.

This record is specific to one sample and one installed firmware build. The original China CID remains different from the Global manifest CID; no broad locked-boot certification is claimed. No serial numbers, IMEIs or device identifiers are published.

## Logs and privacy

Logs and cached device metadata are stored locally in `Logs/`. Redaction is best-effort; review reports before sharing. Never post device serials, IMEI, UID, eSIM IDs, unlock data/keys, or personal file paths. Do not commit firmware packages or local device data.

## Project status and attribution

MotoFlasher is independent and is not affiliated with Motorola, Lenovo, or Google. Product names identify compatible platforms only. The project was inspired by MotoFlashPro; original source provenance and any applicable licenses must be verified before public distribution. No open-source license is granted by this preparation package. See [LICENSING.md](LICENSING.md). Trademark/logo assets and screenshots with private data have deliberately been excluded.

See [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md).
