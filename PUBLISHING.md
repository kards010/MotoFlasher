# Maintainer publishing guide

This package is prepared for `https://github.com/kards010/MotoFlasher`. No remote changes have been made. Start in a private repository or private staging environment until the licensing questions in LICENSING.md are resolved. Do not upload this source publicly before that clearance.

1. Extract this ZIP. The repository files are at its root; keep hidden `.github` and `.gitignore` files.
2. Install Git for Windows. From CMD, clone your existing repository into a new folder:

   ```bat
   git clone https://github.com/kards010/MotoFlasher.git MotoFlasher-repo
   cd MotoFlasher-repo
   git checkout -b prepare-v1.2.2
   ```

3. Copy the extracted package contents into `MotoFlasher-repo`. Review any existing README before replacing it. Check the licensing requirements. When cleared, add the correct LICENSE and required notices, and update the README's licensing statement.
4. Review exactly what will be committed. Avoid logs, credentials, proprietary assets and firmware.

   ```bat
   git add .
   git status
   git diff --cached --stat
   git commit -m "Prepare MotoFlasher v1.2.2 beta"
   git push -u origin prepare-v1.2.2
   ```

5. Open a pull request to main, review the diff, and merge only when satisfied. If Actions are enabled, the supplied workflow runs tests and compiles a Windows x64 candidate. It never publishes a release automatically. You can also use Actions > Windows build and offline tests > Run workflow after merging.
6. Download the `MotoFlasher-Windows-x64` artifact from a successful Actions run. Test the EXE on Windows with Dry-Run. Verify the SHA-256 with `certutil -hashfile MotoFlasher_by_Kards.exe SHA256` and compare with SHA256SUMS.txt.
7. On the Releases page, create tag `v1.2.2` on the exact tested commit (check that the tag is unused), mark it as pre-release, paste the public portion of RELEASE_NOTES.md, attach the EXE, checksum, and required notices. Publish only after licensing and testing are complete.

Suggested repository description: Independent Windows Fastboot utility for Motorola and Lenovo devices with XML automation, checksum verification and diagnostics.

Suggested topics: motorola, lenovo, fastboot, adb, android, firmware, python, tkinter, windows.
