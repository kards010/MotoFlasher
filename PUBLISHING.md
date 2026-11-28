# Maintainer publishing guide

## Current release candidate: MotoFlasher v1.2.3-dev.5

The GitHub repository contains a tested development candidate on `main`; **a public GitHub Release for dev.5 has not been created**. Do not mark this build stable. The repository's [LICENSING.md](LICENSING.md) still identifies unverified rights for the original MotoFlashPro-derived code, third-party dependencies and artwork. **Do not publish EXE/assets until the maintainer has confirmed redistribution rights and included any required notices.**

Before release:

1. Resolve [LICENSING.md](LICENSING.md): verify upstream MotoFlashPro code provenance and permission to redistribute, add the necessary LICENSE/NOTICE files, and confirm binary dependency attribution including Python, Tcl/Tk and PyInstaller.
2. Smoke-test the Windows x64 EXE locally: starts correctly; hardware discovery works; Dry-Run sends no flashes; `Verify Locked Boot (ADB)` reads and exports properly; `Manual Lock...` opens a high-risk confirmation but **do not run a destructive lock** merely for testing. Test MediaTek/unknown blocking with mocks rather than a real device.
3. Open the successful build https://github.com/kards010/MotoFlasher/actions/runs/46149854590/artifacts/15264998200 and extract `MotoFlasher_by_Kards.exe` and `SHA256SUMS.txt`. GitHub's Actions artifact is temporary.
4. On https://github.com/kards010/MotoFlasher/releases/new, create the unused tag `v1.2.3-dev.5` from the exact tested commit `9ccb143c5b0ab2639b6838316a95f3b646b46965`, choose title `MotoFlasher by Kards v1.2.3-dev.5 (Experimental Prerelease)`, and select **Set as a pre-release**.
5. Use [RELEASE_NOTES.md](RELEASE_NOTES.md) as the basis for the public body (omit the maintainer-only publication instructions). Upload the tested EXE, checksum and all required notices. Verify checksums before publishing.
6. Publish the prerelease only after these checks are satisfied. Confirm that its release page shows the expected tag, prerelease status and assets.

### Rationale for prerelease status

The 61 unit tests and Windows build passed. On one XT2611-1, the user reported Global bootloader lock with green Verified Boot and nine successful functional checks. That evidence does not cover OTA, the other boot slot, other phones or a general cross-region lock policy. v1.2.3-dev.5 intentionally relaxes manual Qualcomm bootloader locking validation, which can permanently brick incompatible devices. MediaTek and unknown chipsets remain blocked.

No firmware, drivers, platform-tools, device serial numbers, logs, unlock data or copyrighted branding should be bundled without separate authorization.
