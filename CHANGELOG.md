# Changelog

## 1.2.3-dev — Manual stock relock (unreleased)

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
