# Device and firmware compatibility

**Scope: v1.2.2 public prerelease; v1.2.3-beta.1 experimental beta candidate, with one-device hardware evidence**

MotoFlasher implements Motorola-style Fastboot XML firmware workflows. Some Lenovo phones share this firmware architecture; many others do not. A Qualcomm chipset, a working Fastboot connection, or a similar model name alone does not establish flashing compatibility.

## Firmware formats

| Format / protocol | Current support |
| --- | --- |
| Motorola-style flashfile.xml and servicefile.xml | Supported parser and known operations; live preflight restrictions apply |
| Standard ADB/Fastboot diagnostics | Device-dependent |
| Fastbootd mode transitions | Implemented; device-dependent |
| Motorola-specific OEM commands | Only recognized commands; bootloader support varies |
| Qualcomm EDL / QFIL / QPST / Firehose (rawprogram.xml, patch.xml) | Not supported |
| MediaTek scatter, Unisoc PAC | Not supported |
| OTA payload.bin installation | Not supported |

## Lenovo device research

These are research candidates, not a live-flashing approval list. No additional Lenovo model is certified as hardware-tested on v1.2.2.

| Device | Model / platform | Evidence and current status |
| --- | --- | --- |
| Legion Y70 (2026) | XT2611-1 / avr / SM8845 / China PRC CID 0x000B / 512 GB | **One handset hardware-tested**: Global Android 17 A171WWH.15-43 with locked green boot and 9/9 reported functional checks; China restoration A171WWH.42-35-16 via MotoFlasher dev.11 full XML, `retcn`, successful **in-app** `oem lock`, post-lock boot, `ro.boot.flash.locked=1`, Verified Boot `green`. These are exact-build single-unit reports only. OTA, slot B, other CIDs, failed-boot recovery and broader firmware compatibility unverified. See validation record below. |
| K12 Pro | XT2091-7 / XT2091-8, cebu | Candidate; related device platform and public firmware listings. Exact XML contents and beta hardware behavior not validated. |
| K12 Note | XT2083-4, guamp | Candidate; public firmware listings. Exact XML and hardware behavior not validated. |
| K13 Note | XT2127-3, capri (documented variant) | Candidate; exact XML and hardware behavior not validated. Other SKUs must be assessed separately. |
| K13 Pro | XT2129-3, caprip | Candidate; exact XML and hardware behavior not validated. |
| Legion Y70 (2022) | L71091 | Documented QPST/QFIL packages; that flashing format is unsupported. Not the same platform as the 2026 model. |
| Legion Y90 | L71061 | Documented QPST packages; that flashing format is unsupported. |
| Legion Phone Duel 2 | L70081 | Documented QPST packages; that flashing format is unsupported. |
| Other Lenovo phones and tablets, including K14, Legion Duel, Z-series and Legion tablets | Various | Unverified. Do not assume compatibility. |
| Motorola smartphones | Various | Intended for compatible stock XML packages; model/build-specific live compatibility not established by format support alone. |

### Evidence references

These links are for device identification and firmware-format research, not endorsements of third-party firmware downloads or claims of live compatibility.

- [Lenovo K12 Pro device metadata (LineageOS)](https://github.com/LineageOS/lineage_wiki/blob/main/_data/devices/cebu_variant2.yml)
- [K12 Note / K12 Pro model and firmware directory notes](https://mirrors.lolinet.com/firmware/lenomola/2020/README.html)
- [K13 Note documented capri variant (LineageOS)](https://lineageos.github.io/lineage_wiki/devices/capri/install/variant3/)
- [K13 Pro documented caprip variant (LineageOS)](https://blob.lineageos.org/preview/wiki/506566/devices/caprip/variant2/)
- [Legion Y70 2022 QFIL package documentation](https://droidwin.com/how-to-unbrick-lenovo-legion-y70-via-qfil/)
- [Legion Y90 QPST package listing](https://romdevelopers.com/index.php?a=downloads&b=folder&id=47979)
- [Legion Phone Duel 2 QPST package listing](https://romdevelopers.com/index.php?a=downloads&b=folder&id=48065)

## Verified-on-one-device report (2026-11-28)

**Legion Y70 2026 / XT2611-1 / avr, PRC, CID 0x000B, 512 GB:** The tester completed China-to-Global A171WWH.15-43 flashing, later the exact Global-to-Global full XML flash, and issued `fastboot oem lock` **manually in CMD**. Bootloader returned `Bootloader is now locked`. After boot, Android reported `ro.boot.flash.locked=1`, Verified Boot `green`, the expected `avr_g` fingerprint, and `teleu` carrier. All nine reported functional checks passed (calls, mobile data, Wi-Fi/Bluetooth, front/rear cameras, biometrics, GPS, Google services, charging/audio, and stability). **No OTA or slot B testing.** This is a user-reported sample, not a general approval for cross-region relock, other CIDs, or other devices. The software's manual lock flow did not issue the successful hardware lock.

In v1.2.3-beta.1, **manual locking deliberately omits firmware/region/rollback/CID/session checks** while retaining single-device targeting, bootloader mode and typed confirmation. **Detected MediaTek processors are blocked; unrecognized processors are not blocked by the processor filter and receive an additional warning.** The app cannot establish that an unidentified chipset is non-MediaTek or that locking is safe. Verify Locked Boot (ADB) is a read-only Android-property report, not an independent certificate of firmware origin or future recoverability.

## Beta.1 hardware evidence — 2026-11-30

On one XT2611-1, MotoFlasher dev.11 executed the full `avr_cn` Android 17 A171WWH.42-35-16 restoration, with 51/51 preview image MD5 matches and command completion. The user set carrier `retcn`; the app sent `fastboot oem lock` and received `Bootloader is now locked` / `OKAY`. Post-lock the phone booted Android; fresh Fastboot reported China `avr_cn` bootloader, `flashing_locked:SDP`, enforcing verity and `retcn`. Separate user ADB readings were `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`, `ro.carrier=retcn`.

**Limitation:** In this test, the lock occurred before an independently documented boot of the newly flashed China ROM, so the successful result should not be treated as a safe procedure for others. No China functional checklist or OTA installation result has been submitted. The prior Global result and 9/9 PASS functionality belong to the Global build, **not to the current China build**.

Beta.1 retains intentionally permissive **manual** locking on non-detected-MediaTek devices. This does not ensure signed firmware, rollback integrity or device recovery; even a detected chipset or green boot on one sample is not a universal safety guarantee.

## Fastboot detection versus lock state

The app recognizes single Fastboot devices even when the bootloader reports `flashing_locked:SDP`. v1.2.3-dev.8 adds a read-only refresh when the GUI has stale offline status and an optional probe of a known installed `C:/adb/fastboot.exe`; no unlock/flash/lock command is automatically retried. A device that is connected in Fastboot but **LOCKED** is **not eligible for live flashing** until unlocked by its supported device procedure. Do not conflate connection health with flashing authorization.

## What v1.2.2 checks, and what it does not

Stock live mode requires an exact firmware XML phone_model / Fastboot product match, accepted patch-date sources, a non-older firmware security patch, known operation types, an MD5 for every active flash image, and compatible carrier information when available. Dry-Run is enabled by default. An unlocked bootloader does not guarantee firmware compatibility.

MD5 confirms consistency with a manifest, not firmware origin. Rollback-index telemetry is diagnostic; it is not a complete device-to-firmware rollback gate. GPT, dynamic partition capacity and cryptographic trust are not fully validated. Do not bypass a preflight block, cross-flash because devices share a codename, or relock after an unverified mixed firmware flash.

## Compatibility reports

Use the [device compatibility report template](https://github.com/kards010/MotoFlasher/issues/new?template=device_compatibility.md) to report read-only detection and dry-run results first. A full hardware test must distinguish successful Fastboot commands from successful Android boot and working device functions. No one should flash a device solely to populate this list.

Do not share serial numbers, IMEIs, UID, unlock data or keys, personal paths, or unredacted logs. Do not upload firmware binaries.
