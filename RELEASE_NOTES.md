# MotoFlasher by Kards v1.2.3-beta.1 — Experimental Windows beta candidate

**Status: release candidate only. Not yet a public GitHub Release.** Publishing requires redistribution-rights/attribution clearance in [LICENSING.md](LICENSING.md) and a Windows binary smoke test. The v1.2.3-beta.1 build is currently produced by the Windows GitHub Actions workflow, not a permanent release attachment. No commercial support or universal device compatibility is claimed.

## Key changes since v1.2.2

- Fastboot/ADB detection, device refresh, single-device targeting and mode-specific reboot commands improved. On Android (ADB), **Reboot Bootloader** uses a separately confirmed, uniquely targeted `adb reboot bootloader` flow; on Fastboot it uses the corresponding Fastboot command. No pending write is replayed after mode transitions.
- Exact-reference experimental regional conversion/restore profiles for a studied Lenovo Legion Y70 2026 XT2611-1: Global Android 17 A171WWH.15-43 and China Android 17 A171WWH.42-35-16, with image checksums and full XML operations. No other Lenovo model is hardware-certified by this evidence.
- Read-only locked-boot ADB report (boot completion, locked flag, verified-boot state, fingerprint, carrier, and slot).
- Manual `oem lock` / `flashing lock` on Fastboot with explicit typed confirmation. Firmware/region/CID/rollback/session matching is **not enforced by manual locking**. Detected MediaTek chipsets are blocked, but unidentified processors are allowed with an extra warning. **The manual locking option can permanently brick the device if firmware is incompatible.** It is not an automated safety check or encouragement to relock cross-region.

## Hardware evidence (one sample only)

**Test device:** Lenovo Legion Y70 2026, XT2611-1, `avr`, Qualcomm SM8845, China hardware CID `0x000B`, UFS 512GB.

**Global path (2026-11-28):** China-to-Global and exact Global reflash were user-reported successful. Android 17 `A171WWH.15-43` / `avr_g` / `teleu` booted with bootloader locked and Android Verified Boot `green`. Locking was performed **manually using Windows CMD**, not MotoFlasher. Nine user-reported functional tests passed: calls, SIM/mobile data, Wi-Fi/Bluetooth, cameras, biometrics, GPS, Google services, charging/audio/mic, stability.

**Return to China (2026-11-30):** In dev.11, MotoFlasher loaded all 63 reference XML operations, reported 51/51 preview MD5 image checks, and finished the full China `A171WWH.42-35-16` flash command sequence. The tester configured `retcn`. MotoFlasher itself issued `fastboot oem lock` and logged `Bootloader is now locked` / `OKAY`. Android subsequently connected via ADB. Later Fastboot telemetry showed original China `avr_cn` bootloader and `flashing_locked:SDP` with enforcing verity. The tester independently reported `ro.boot.flash.locked=1`, `ro.boot.verifiedbootstate=green`, and `ro.carrier=retcn`.

**Ordering caveat:** The China run locked before a separately recorded unlocked-Android boot. Although this device subsequently booted successfully, that is not evidence the ordering is generally safe.

**Unverified:** China-ROM nine-functional checklist, OTA installation, slot B after lock, other CIDs/models/builds, recovery from a failed relock, and MediaTek cross-region workflows. A single green boot does not certify manufacturer approval or other firmware combinations.

## Distribution and safety

- **Extremely risky operations:** XML flashing may erase all data; incompatible manual relock can permanently disable normal recovery. Verify firmware authenticity, rollback indexes and recovery methods independently. This beta does not guarantee anti-brick protection.
- Do not ship firmware ROMs, third-party Android platform tools, USB drivers, unlock keys, hardware IDs, personal logs or logo assets without proper authorization. Firmware/driver downloads in the app are external links, not bundled releases.
- Windows EXE is unsigned. Verify SHA-256 from the checksum file supplied alongside the Windows candidate.
- Review [COMPATIBILITY.md](COMPATIBILITY.md), [LICENSING.md](LICENSING.md), and [PUBLISHING.md](PUBLISHING.md). Source code and third-party components may require rights/notice confirmation.

## Proposed GitHub prerelease (after clearance)

- Tag: `v1.2.3-beta.1` (not created)
- Title: `MotoFlasher by Kards v1.2.3-beta.1 (Experimental Beta)`
- Target: exact `1.2.3-beta.1` source commit with a successful Windows Actions build
- Status: **Pre-release**, not latest stable
- Assets: `MotoFlasher_by_Kards.exe`, `SHA256SUMS.txt`, and all necessary third-party notices

Do not publish a public prerelease before legal/attribution clearance and real Windows EXE smoke testing. The Actions artifact is temporary, not a permanent GitHub release asset.
