# Contributing

This is a beta candidate. Use synthetic fixtures and dry-run tests for development; automated tests must not contact real phones or run destructive commands.

For bug reports, provide version, Windows version, model/SKU, firmware build, operation, expected and actual result, and redacted logs. Clearly distinguish Dry-Run, successful Fastboot writes, and confirmed Android boot. Do not report an untested downgrade as verified.

Run `python -m unittest -v test_motoflasher` before submitting a proposed change. Keep compatibility checks, explicit confirmation and failure handling intact. Add regression tests for new device parsers. Never include firmware binaries, personal device identifiers or private keys in patches.

Contributions and redistribution should begin only once the project's licensing is settled (see LICENSING.md).
