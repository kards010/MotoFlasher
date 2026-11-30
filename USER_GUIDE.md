# MotoFlasher by Kards — User Guide (v1.2.3-beta.1)

**Platform:** Windows x64  
**Release stage:** Experimental beta candidate (not a stable or universally compatible firmware flashing tool)  
**Project:** [MotoFlasher by Kards](https://github.com/kards010/MotoFlasher) · [Compatibility](COMPATIBILITY.md) · [Release notes](RELEASE_NOTES.md) · [Report an issue](https://github.com/kards010/MotoFlasher/issues)

> [!CAUTION]
> **Flashing, unlocking and manual bootloader locking are high-risk operations.** They can erase your data, disable your phone or permanently prevent ordinary recovery. The GUI cannot verify every manufacturer signature, rollback fuse, slot or partition combination. **Begin with read-only diagnostics and Flash Dry-Run Only.** This guide is not authorization to flash or relock a phone.

## Contents

1. [Before you start](#1-before-you-start)
2. [Get and verify the Windows application](#2-get-and-verify-the-windows-application)
3. [Set up the phone and USB tools](#3-set-up-the-phone-and-usb-tools)
4. [Understand the six sections](#4-understand-the-six-sections)
5. [Connect via Android ADB or bootloader Fastboot](#5-connect-via-android-adb-or-bootloader-fastboot)
6. [Load a firmware XML and run a safe preview](#6-load-a-firmware-xml-and-run-a-safe-preview)
7. [What to check before any live firmware flash](#7-what-to-check-before-any-live-firmware-flash)
8. [Bootloader unlock, manual lock and post-boot verification](#8-bootloader-unlock-manual-lock-and-post-boot-verification)
9. [Carrier tools and logs](#9-carrier-tools-and-logs)
10. [Troubleshooting](#10-troubleshooting)
11. [Verified hardware results and limitations](#11-verified-hardware-results-and-limitations)

## 1. Before you start

- Use a Windows x64 PC with permission to install drivers and platform tools.
- Back up everything important. **Unlocking the bootloader wipes data**, and a full firmware XML can erase userdata and other storage or configuration.
- Charge the device and use a reliable data-capable USB cable and port. Disconnect other Android phones while diagnosing or operating on one target.
- Know the **exact SKU/model, hardware chipset, current firmware build and region/carrier, bootloader state, target build, and recovery method**. Sharing a codename or chipset does not establish compatibility.
- Obtain **authentic firmware for that exact phone/build** and verify manufacturer rollback, bootloader, partition, radio and signature compatibility *independently*. MD5 hashes in an XML only check file consistency relative to that XML.
- Read [COMPATIBILITY.md](COMPATIBILITY.md) before attempting anything beyond read-only operations. **Most Motorola/Lenovo variants are not hardware-certified by beta.1.**

## 2. Get and verify the Windows application

1. Open the [Windows CI workflow](https://github.com/kards010/MotoFlasher/actions/workflows/windows-build.yml). For beta.1, the [validated Actions run](https://github.com/kards010/MotoFlasher/actions/runs/46355915094) produced the Windows artifact. **CI artifacts are temporary**; if a beta GitHub Release is published later, get the EXE and checksum together from the same release.
2. Download the **MotoFlasher-Windows-x64** ZIP, extract it, and find these two files:
   - \`MotoFlasher_by_Kards.exe\`
   - \`SHA256SUMS.txt\`
3. Keep both from the **same build**. In File Explorer, open that folder and use its address bar to launch \`powershell\` (or open PowerShell and change to that folder).
4. Run:

   \`\`\`powershell
   $expected = ((Get-Content .\SHA256SUMS.txt -Raw).Trim() -split '\s+')[0]
   $actual = (Get-FileHash .\MotoFlasher_by_Kards.exe -Algorithm SHA256).Hash.ToLowerInvariant()
   if ($actual -ieq $expected) {
       'PASS: SHA-256 matches'
   } else {
       throw 'FAIL: SHA-256 mismatch — do not run this executable'
   }
   \`\`\`

5. If the hashes match, launch \`MotoFlasher_by_Kards.exe\`. The Windows executable is **unsigned**; use only a build you trust. Check the code/source and malware scans as appropriate. **A hash match does not prove the EXE is safe**; it only proves it matches the provided checksum.

> [!NOTE]
> As of this guide's creation, **v1.2.3-beta.1 is a candidate, not a published public GitHub Release**. The existing v1.2.2 Release is older and does not have all of beta.1's features. Public distribution is subject to [licensing and attribution clearance](LICENSING.md) and a Windows smoke test.

## 3. Set up the phone and USB tools

1. Install the [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) (ADB and Fastboot). The app's **Install ADB & Fastboot** button attempts a Windows \`winget\` installation of Google's Platform-Tools; a manual install is also possible.
2. If Windows does not recognize the handset, install the [Motorola USB drivers](https://en-us.support.motorola.com/app/usb-drivers). **Install Moto USB Drivers** opens the manufacturer's download page; it does not itself silently install drivers.
3. On Android, go to **Settings → About phone** (menu text varies by ROM), tap **Build number** seven times if necessary to enable Developer options, then enable **USB debugging**. **OEM unlocking** is needed only when you intend to use the manufacturer's supported unlock procedure; its presence does not mean the phone can or should be unlocked.
4. Plug in one phone. Accept the **Allow USB debugging** authorization on the phone if prompted.
5. In MotoFlasher, use **Refresh Device**. In Section 1, **Fastboot Binary → Browse...** lets you select \`fastboot.exe\` if the configured path is wrong.

Optional read-only Windows checks (CMD):

\`\`\`cmd
adb devices
fastboot devices
\`\`\`

Each lists phones **in its own mode**. Android normally appears under ADB; bootloader Fastboot normally appears under Fastboot, not both.

## 4. Understand the six sections

| Section in the app | Purpose |
| --- | --- |
| **1. Stock Firmware & XML Profile** | Select extracted firmware folder, Fastboot binary, \`flashfile.xml\` or \`servicefile.xml\`, or **Load Custom XML...** |
| **2. Partition Execution Queue** | View steps and status, inspect selections, use **Verify MD5**, **Export Plan** and the **Flash Dry-Run** preview. Advanced **ARB Safe Skip (Legacy)** and **vbmeta** options are experimental and hazardous. |
| **3. Bootloader Unlock & Relock** | Read unlock data, visit official Motorola portal, input approved unlock key, explicitly request bootloader Fastboot from ADB, **Manual Lock...**, or **Verify Locked Boot (ADB)**. |
| **4. Carrier Channel Configuration** | Read/select a carrier channel and optionally **Apply Carrier** or **Erase Carrier** with confirmation. These commands can affect network service. |
| **5. Flash Execution Controls** | **Flash Dry-Run Only**, **Start Flash Sequence**, progress, and **Abort**. The checkbox controls **flashing only**, **not** Manual Lock. |
| **6. Output Console** | Live command output, **Open Logs Folder**, **Save As...**, and console clearing. Logs are saved locally. |

The device information strip across the top shows connection mode (ADB, FASTBOOT, OFFLINE), bootloader state, model/codename, slot, carrier and available diagnostics. **Connection mode and locked/unlocked state are different things.**

## 5. Connect via Android ADB or bootloader Fastboot

### If the phone is running Android

1. Enable USB debugging, authorize the PC, and select **Refresh Device**.
2. The app should display **ADB**. An empty \`fastboot devices\` result **is normal** while Android is running.
3. To enter bootloader mode, click the toolbar **Reboot Bootloader** or **Section 3 → Enter Fastboot (ADB)...**. Confirm the reboot. From ADB, beta.1 verifies one authorized device and issues a targeted **\`adb reboot bootloader\`** only on your explicit request.
4. When the phone reaches bootloader Fastboot mode, click **Refresh Device**. The strip should change to **FASTBOOT**. **No lock, unlock, erase or flash is automatically queued**.

### If the phone is already in bootloader Fastboot

- Click **Refresh Device**. Read-only commands such as toolbar **getvar all** and **oem hw** require a single detected Fastboot target.
- **Bootloader: LOCKED** or \`securestate: flashing_locked:SDP\` describes a working Fastboot connection that **does not permit live firmware flashing**. Do not treat it as a USB detection error.
- From Fastboot, **Reboot Bootloader** invokes a targeted Fastboot reboot. **Reboot FastbootD** is separate and does not necessarily enter the bootloader mode required by every operation.

If the app is still refreshing, allow the operation to finish before clicking another control. No unsafe write should be retried automatically after a stale connection refresh.

## 6. Load a firmware XML and run a safe preview

**Recommended first exercise: preview only.** No physical flashing is needed.

1. In **Section 1**, click **Firmware Folder → Browse...** and select the **extracted** firmware folder containing the XML and its referenced image files; or use **Load Custom XML...**.
2. Choose the profile:
   - **\`flashfile.xml (Clean Install / Wipe)\`**: a full clean sequence usually includes user-data erase.
   - **\`servicefile.xml (Keep Data)\`**: generally omits selected userdata erase steps, but **does not guarantee data preservation**. Other cleanup/radio commands may still wipe settings or configuration.
3. Review the loaded **manifest product**, detected firmware carrier and patch. The app shows queued operations and their images in Section 2.
4. Let the background checksum scan finish. Click **Verify MD5** if needed. Resolve **Missing / unsafe file**, **MD5 FAILED**, or unknown firmware metadata before doing anything live.
5. For normal reference firmware, keep **vbmeta = normal**. Do **not** activate **ARB Safe Skip (Legacy)**, \`skip\` vbmeta or \`disable_verity\` as a workaround for a blocking error. These options do not make downgrades safe.
6. Keep **Section 5 → Flash Dry-Run Only CHECKED** (default). Click **Start Flash Sequence**. In the console, look for \`[DRY-RUN]\` lines and review the exact command order, selected partitions, data erases and warnings. **Export Plan** saves a text preview; it is not a validated standalone flash script.
7. Do not proceed if the firmware/product, region, rollback evidence, partition or expected operation list does not match verified manufacturer information.

A dry-run **previews commands; it does not prove** those commands will succeed on a phone.

## 7. What to check before any live firmware flash

> [!WARNING]
> A live flash can rewrite GPT, bootloader, radio, system partitions and erase data. A failed mid-sequence flash can leave the phone unbootable. **There is no universal safe step-by-step flash for all supported-looking phones.**

Only consider **unchecking Flash Dry-Run Only** after *all* of the following have been independently established:

- You have a **complete, authentic exact-device firmware** package and a verified backup/recovery path.
- The manufacturer-authorized bootloader unlock was completed; the app shows a freshly detected **FASTBOOT** target with an **UNLOCKED** state. A locked phone cannot be live-flashed by this workflow.
- SKU, product/variant, carrier, region, partitions and intended flash XML match the verified source configuration. Some exact pinned XT2611-1 reference profiles have special variant rules; they are **not** a universal product mismatch override.
- Firmware and device anti-rollback compatibility were checked beyond security patch dates and limited RIL/AVB telemetry.
- All required files, checksum checks, selected steps, storage layout and intended user-data erases were reviewed. You understand that **Stop on Error** is not a guarantee that prior writes can be undone.
- You can tolerate **complete data loss** and have an independent recovery method if anything fails.

For a separately verified supported profile, **Start Flash Sequence** with Dry-Run **unchecked** invokes fresh preflight validation and requires an explicit stock or experimental confirmation before executing writes. **Abort** requests stopping *after the current command*; do not unplug a phone while a command is active.

After a completed flash, verify Android boots and inspect the ROM, carrier and basic functions **before considering any manual relock**. Never relock after a partial flash, uncertain rollback state, mixed images, failed boot or an unfamiliar firmware combination. The app does not automatically reboot or relock at the end of these experimental reference flows.

## 8. Bootloader unlock, manual lock and post-boot verification

### Manufacturer-authorized unlock (erases user data)

1. First determine whether the **exact device/SKU** is eligible for the **official Motorola unlock workflow** and understand the warranty and data-loss implications.
2. With one recognized bootloader Fastboot device, use **Section 3 → Get Unlock Data**, then **Copy String**.
3. Use **Motorola Unlock Portal...** only if it applies to your device and follow its official process. Do not share unlock tokens, keys or device identifiers in screenshots or issue reports.
4. If you receive an official, eligible **20-character unlock key**, the app provides an **Unlock Key** field and **Unlock Bootloader** command. It asks for confirmation and instructs you to follow the phone's on-screen bootloader prompt. **This wipes user data**; the official portal may reject unsupported devices.

### Manual bootloader lock — extremely high risk

- **If already LOCKED: do not lock again.** If uncertain, check the fresh Fastboot state first.
- Section 3 offers **Relock Command** choices \`oem lock\` and \`flashing lock\` with a separate **Manual Lock...** button. These are **real commands**, not part of Flash Dry-Run. **The app's manual lock does not validate firmware region, CID, rollback, signed stock state, slot integrity or prior flash completion.**
- A recognized MediaTek chipset is blocked from the manual lock path; **an unidentified chipset is *not* automatically blocked**, and neither case proves firmware compatibility. One successful XT2611-1 test cannot justify locking a different device or build.
- **Do not use Manual Lock to finish an unverified cross-region conversion.** Only consider a relock if you have independent manufacturer-suitable firmware/boot-chain evidence and a reliable recovery plan. The app requires explicit typed \`LOCK BOOTLOADER\` confirmation, but that is **not** a safety certificate.
- The project currently has no automatic relock step. If a manual lock was completed, **boot and check the Android state before relying on it**.

### Safe, read-only post-boot verification

With Android running and **one authorized ADB device**, click **Section 3 → Verify Locked Boot (ADB)**. It reads boot completion, lock state, Verified Boot status, fingerprint, carrier and slot, and saves a report in \`Logs/LockedBootVerification_*.txt\`.

Optional CMD checks:

\`\`\`cmd
adb shell getprop sys.boot_completed
adb shell getprop ro.boot.flash.locked
adb shell getprop ro.boot.verifiedbootstate
adb shell getprop ro.carrier
\`\`\`

On a legitimately locked, successfully verified reference boot, \`1\` for \`ro.boot.flash.locked\` and \`green\` for Verified Boot are expected; carrier depends on the actual firmware (for example \`retcn\` for China or \`teleu\` for the studied Global build). These readings **do not validate OTA behavior, both boot slots or recovery from later failures**.

## 9. Carrier tools and logs

- Section 4 **Apply Carrier** sends a supported Fastboot OEM carrier configuration request with confirmation; **Erase Carrier** can affect provisioning or cellular service. Do not use them experimentally or assume changing the string creates a compatible radio/OTA configuration.
- Section 6 **Open Logs Folder** opens the application's \`Logs\` directory. **Save As...** exports the visible console. Logs include startup/detection results, \`[DRY-RUN]\` previews, command status and errors.
- **Before sharing any log**, remove serial numbers, IMEI, UID, unlock material, tokens, local file paths and other private device details. Do not upload firmware binaries to public issues.

## 10. Troubleshooting

| What you see | Interpretation / safe first action |
| --- | --- |
| \`Android (ADB) detected. No Fastboot device is expected...\` | Normal in Android mode. Use **Reboot Bootloader**, explicitly confirm, wait for the phone to enter Fastboot and then **Refresh Device**. |
| \`fastboot devices\` is empty | The phone may be running Android, in another mode, disconnected, or missing the correct USB driver. Check the phone screen, cable, Windows driver and \`adb devices\`. |
| **ADB unauthorized** / device missing | Unlock the phone screen and accept the PC's USB debugging authorization; check USB cable/driver. |
| **FASTBOOT + LOCKED** / \`flashing_locked:SDP\` | The bootloader is recognized but is **not unlocked for live flashing**. Do not repeatedly issue flash or lock commands. |
| Fastboot binary incorrect or stale/offline GUI state | In Section 1 choose the verified \`fastboot.exe\`, then **Refresh Device**. The app checks the selected tool, with an optional known \`C:/adb/fastboot.exe\` fallback. |
| More than one device detected | Disconnect extras. MotoFlasher requires **one** unambiguous target for these operations. |
| Firmware XML model/product mismatch, missing MD5 or failed checksum | Stop; obtain the **correct exact-device firmware**. Do not rename XML product fields or skip integrity checks to force acceptance. |
| **Rollback warning**, region/CID mismatch or failed live flash | **Stop.** Review full telemetry, original firmware, image authenticity and recovery options. Do **not** force a downgrade, blindly retry, or lock the bootloader. |
| \`Manual Lock\` reports already locked | No second lock is necessary. Use Android's read-only **Verify Locked Boot (ADB)** instead. |
| **Abort** during flash | The current command may still be running. Do not disconnect or reboot until it is safe to do so; inspect the log for incomplete writes. |

If you need help, open a [GitHub Issue](https://github.com/kards010/MotoFlasher/issues) with the app version, approximate phone model/SKU, **sanitized** log excerpts, the selected XML profile and whether you were in ADB or bootloader Fastboot mode. Exclude IMEI, serial, tokens and private paths.

## 11. Verified hardware results and limitations

**One** Lenovo Legion Y70 2026 XT2611-1, \`avr\`, Qualcomm SM8845, PRC hardware CID \`0x000B\`, 512 GB was user-tested:

- **China Android 17 → Global Android 17**: exact \`A171WWH.15-43\` global firmware and subsequent Global reflash worked on that handset. The tester relocked using **Windows CMD**, then reported \`ro.boot.flash.locked=1\`, Verified Boot \`green\`, carrier \`teleu\`, and **9/9** user-reported functionality checks passed.
- **Global Android 17 → China Android 17**: MotoFlasher **dev.11** completed the \`A171WWH.42-35-16\` XML sequence, reported **51/51** preview MD5 matches, applied \`retcn\`, then **the application itself** sent \`fastboot oem lock\` and received \`Bootloader is now locked\` / \`OKAY\`. After Android boot, the user verified \`ro.boot.flash.locked=1\`, Verified Boot \`green\`, carrier \`retcn\`.
- **Crucial sequencing note:** On the recorded China restoration, the user locked **before** an independently logged boot test of the newly installed ROM. The eventual boot worked for this **one** unit; **do not copy this order as a general procedure**.

**Not validated:** China-ROM full functionality checklist, Android 17 → Android 16 downgrade, OTA installation, slot B locked boot, failed-lock recovery, other devices/CIDs/regions, MediaTek cross-region ROM workflows, EDL/QFIL/QPST, MediaTek scatter, Unisoc PAC and OTA \`payload.bin\` flashing.

See [COMPATIBILITY.md](COMPATIBILITY.md) and [RELEASE_NOTES.md](RELEASE_NOTES.md) for current scope. **This guide describes how to operate the controls; it cannot certify that flashing a particular phone is safe.**
