import ctypes
import datetime
import hashlib
import json
import os
import re
import queue
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

APP_TITLE = "MotoFlasher by Kards v1.2.3-beta.1 - Motorola & Selected Lenovo Fastboot Utility"
VERSION = "1.2.3-beta.1"

ARB_PROTECTED_PARTITIONS = {
    "partition",
    "bootloader",
    "preloader",
    "abl",
    "xbl",
    "xbl_config",
    "tz",
    "rpm",
    "hyp",
    "devcfg",
    "keymaster",
    "aop",
    "qupfw",
    "uefisecapp",
}

ARB_PROTECTED_FILES = {
    "gpt.bin",
    "bootloader.img",
    "preloader.bin",
}

COMMON_CARRIERS = [
    "retus",
    "reteu",
    "teleu",
    "retcn",
    "retgb",
    "retde",
    "retapac",
    "retin",
    "retbr",
    "retla",
    "tmo",
    "vzw",
    "att",
    "openchina",
]


def _app_base_dir() -> Path:
    """Return directory containing the EXE or script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resource_path(filename: str) -> Path:
    """Resolve bundled PyInstaller asset or local file path."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / filename
        if candidate.exists():
            return candidate
    return _app_base_dir() / filename


def parse_security_patch_tuple(text: str):
    """Parse a real calendar date; month-only metadata is not an exact patch date."""
    m = re.search(r"(?<!\d)(20\d{2})[-_/.](\d{2})[-_/.](\d{2})(?!\d)", str(text or ""))
    if m:
        try:
            d = datetime.date(*map(int, m.groups()))
            return d.year, d.month, d.day
        except ValueError:
            pass
    return None

def is_lower_security_patch(device_patch: str, firmware_patch: str):
    """Return True for an older patch, False for equal/newer, None for unknown."""
    d = parse_security_patch_tuple(device_patch)
    f = parse_security_patch_tuple(firmware_patch)
    if not d or not f:
        return None
    return f < d


def decode_android_boot_image_patch(image_path: Path):
    """Return a month-level boot header hint, not a verified system patch or rollback index."""
    try:
        with image_path.open("rb") as f:
            head = f.read(48)
        if len(head) < 48 or head[:8] != b"ANDROID!":
            return None
        version = struct.unpack_from("<I", head, 40)[0]
        if version not in (0, 1, 2, 3, 4):
            return None
        os_version = struct.unpack_from("<I", head, 16 if version >= 3 else 44)[0]
        patch = os_version & 0x7ff
        year, month = 2000 + (patch >> 4), patch & 15
        if 2018 <= year <= 2035 and 1 <= month <= 12:
            return f"{year:04d}-{month:02d}-01"
    except OSError:
        pass
    return None

def estimate_moto_build_date(build_tag: str):
    """Estimate (YYYY-MM-01) from Motorola build tag such as W3WW36.65-64-4 (2026) or A171WWH.42-35 (2026-10-01)."""
    if not build_tag:
        return None
    # New Motorola/Lenovo 2026+ style: A171... -> 2026-10-01, A172... -> 2026-11-01
    m_new = re.match(r"^A(1[5-9])(\d)", build_tag.upper())
    if m_new:
        and_ver = int(m_new.group(1))
        sub = int(m_new.group(2))
        year = 2009 + and_ver
        sub_months = {0: 8, 1: 10, 2: 11, 3: 12}
        month = sub_months.get(sub, min(12, max(1, (sub * 2) + 8)))
        return f"{year:04d}-{month:02d}-01"
    # Classic Motorola letter-year code: U=2024 (A14), V=2025 (A15), W=2026 (A16), X=2027 (A17)
    letter_years = {"T": 2023, "U": 2024, "V": 2025, "W": 2026, "X": 2027, "Y": 2028}
    m_old = re.match(r"^([T-Y])(\d?)[A-Z]{2,3}(\d{2})\.", build_tag.upper())
    if m_old:
        year = letter_years[m_old.group(1)]
        q = int(m_old.group(2) or "1")
        month = min(12, max(1, ((q - 1) * 3) + 2))
        return f"{year:04d}-{month:02d}-01"
    return None


TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
DATA_ERASE = {"userdata", "metadata", "cache"}
STOCK_CONFIG_ERASE = {"debug_token", "carrier", "ddr", "apdp", "apdpb"}
STOCK_CONFIG_OEM = {"config unset console", "config unset cmdl"}
ALLOWED_ERASE = DATA_ERASE | STOCK_CONFIG_ERASE


def safe_image_path(folder, filename):
    # Reject absolute paths, Windows drive/UNC paths, traversal and option injection.
    if not filename or not TOKEN.fullmatch(filename):
        raise ValueError(f"Unsafe or unsupported image filename: {filename!r}")
    root = Path(folder).resolve()
    path = (root / filename).resolve()
    if path.parent != root or not path.is_file():
        raise ValueError(f"Missing or out-of-folder image: {filename}")
    return path


def step_args(step, folder, vb_mode="normal"):
    """Allow only known Motorola stock-manifest operations; no arbitrary OEM commands."""
    op, part, name, var = (step[k] for k in ("operation", "partition", "filename", "var"))
    if op == "flash" and TOKEN.fullmatch(part) and name and not var:
        flags = ["--disable-verity", "--disable-verification"] if is_vbmeta_step(step) and vb_mode == "disable_verity" else []
        return flags + ["flash", part, str(safe_image_path(folder, name))]
    if op == "erase" and part in ALLOWED_ERASE and not name and not var:
        return ["erase", part]
    if op == "getvar" and TOKEN.fullmatch(var) and not part and not name:
        return ["getvar", var]
    if op == "oem" and not part and not name:
        if var in ("fb_mode_set", "fb_mode_clear"):
            return ["oem", var]
        if var in STOCK_CONFIG_OEM:
            return ["oem", *var.split()]
    if op in ("reboot", "reboot-bootloader", "reboot-fastboot") and not part and not name:
        if op == "reboot" and var in ("", "fastboot", "bootloader"):
            return ["reboot"] + ([var] if var else [])
        if not var and op != "reboot":
            return ["reboot-bootloader"] if op == "reboot-bootloader" else ["reboot", "fastboot"]
    raise ValueError(f"Unsupported or unsafe XML step #{step['num']}: {op} {part} {var}")


def protected_step(step):
    part = re.sub(r"_[ab]$", "", step["partition"].lower())
    return part in ARB_PROTECTED_PARTITIONS | {"gpt"} or step["filename"].lower() in ARB_PROTECTED_FILES


def is_vbmeta_step(step):
    return step["operation"] == "flash" and step["partition"].lower().startswith("vbmeta")


def legacy_skip_reason(step, vb_mode, service=False):
    """Explicit legacy image exclusions and Keep Data policy."""
    op, part = step["operation"], step["partition"].lower()
    if op == "flash" and protected_step(step):
        return "Skipped (legacy GPT/BL)"
    if is_vbmeta_step(step) and vb_mode == "skip":
        return "Skipped (vbmeta)"
    if service and op == "erase" and part in DATA_ERASE:
        return "Skipped (Keep Data)"
    # Recognized manufacturer cleanup steps remain in the legacy XML sequence.
    return ""


def normalized_props(output):
    props, indexed = {}, {}
    for line in output.splitlines():
        line = re.sub(r"^\(bootloader\)\s*", "", line.strip())
        m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[(\d+)\])?\s*[:=]\s*(.*)$", line)
        if m and m[3] and not m[3].lower().startswith(("not found", "unknown variable")):
            k, i, v = m[1].lower(), m[2], m[3].strip()
            if i is None:
                props.setdefault(k, v)
            else:
                indexed.setdefault(k, {}).setdefault(int(i), v)
    for k, chunks in indexed.items():
        if sorted(chunks) == list(range(len(chunks))):
            props.setdefault(k, "".join(chunks[i] for i in range(len(chunks))))
    return props


def bootloader_state(props):
    """Require explicit lock information; a warranty flag is not unlock status."""
    states = set()
    for key in ("unlocked", "is-unlocked"):
        value = props.get(key, "").strip().lower()
        if value in ("yes", "true", "1"):
            states.add("UNLOCKED")
        elif value in ("no", "false", "0"):
            states.add("LOCKED")
    state = props.get("securestate", "").strip().lower().split(":", 1)[0]
    if state in ("locked", "flashing_locked"):
        states.add("LOCKED")
    elif state in ("unlocked", "flashing_unlocked"):
        states.add("UNLOCKED")
    return next(iter(states)) if len(states) == 1 else "UNKNOWN"


def legacy_preflight(props, model):
    """Experimental only on a device that explicitly reports unlocked.
    Permit the documented AVR regional pair for this project, not arbitrary aliases.
    This is NOT verification of rollback, hardware or boot compatibility.
    """
    if bootloader_state(props) != "UNLOCKED":
        raise ValueError("Legacy downgrade requires an explicitly unlocked bootloader. Locked or unknown state is blocked.")
    product = props.get("product", "").casefold()
    target = model.casefold()
    if not product or not target:
        raise ValueError("Missing product or target variant.")
    if product == target:
        return
    fingerprint = props.get("ro.build.fingerprint", "").casefold().split("/")
    variant = fingerprint[1] if len(fingerprint) >= 3 else ""
    if (product == "avr" and target in {"avr_cn", "avr_g"} and variant in {"avr_cn", "avr_g"}
            and props.get("sku", "").upper() in {"XT2611-1", "XT2611-3"}):
        return
    raise ValueError("Product mismatch: legacy mode permits only an exact product or the explicitly recognized AVR variants.")


def relock_identity(props, original, command):
    """Conservative stock-only screening; not verification of installed signatures."""
    commands = {"oem lock": ("oem", "lock"), "flashing lock": ("flashing", "lock")}
    if command not in commands:
        raise ValueError("Unsupported relock command.")
    if bootloader_state(props) != "UNLOCKED":
        raise ValueError("An explicitly unlocked bootloader is required.")
    if props.get("is-userspace", "").strip().casefold() != "no":
        raise ValueError("Relock requires bootloader Fastboot, not Fastbootd or unknown mode.")
    hardware = " ".join(props.get(k, "") for k in ("cpu", "chipset", "processor", "platform", "soc", "ro.board.platform", "ro.hardware")).casefold()
    if re.search(r"mediatek|dimensity|helio|\bmt[0-9]{4}", hardware):
        raise ValueError("MediaTek relock is not enabled in this development build; never relock after cross-region flashing.")
    if not re.search(r"qualcomm|snapdragon|\b(?:sm|msm|sdm)[0-9]{4}", hardware):
        raise ValueError("Qualcomm chipset could not be established from device data.")
    keys = ("product", "sku", "cid", "ro.carrier")
    unknown = {"", "n/a", "unknown", "none", "null", "-"}
    for k in keys:
        actual = props.get(k, "").strip().casefold()
        expected = original.get(k, "").strip().casefold()
        if actual in unknown or expected in unknown or actual != expected:
            raise ValueError(f"Original stock identity cannot be matched: {k}. Cross-region relock is not supported.")
    for k in ("verity", "verity-state", "verity-mode", "ro.boot.veritymode"):
        if k in props and not re.fullmatch(r"(?:enforcing(?:\s*\(0\))?|enabled|yes|true|1)", props[k].strip(), re.I):
            raise ValueError("Device reports non-enforcing or unknown verity; relock blocked.")
    return commands[command]


# Narrow experimental return-to-factory profile. These are reference hashes from
# the studied package, NOT manufacturer authentication or a universal allowlist.
AVR_CN_MANIFEST = "d574cf29f6f423225693d4f9791d51644d35ca44a0b27c4bd7877a8c3b34fd7e"
AVR_CN_BUILD = "A171WWH.42-35-16"
AVR_CN_CRITICAL = {
    "gpt.bin": "50a89d5b7216512b03b659eceb5b9195e7cd7b9aca2e6d107d8ce1c3b1c24df5",
    "bootloader.img": "c4239a955f6291aff4ddbc6906e3d16a572520ab815fab0a80a5f09abdb62af0",
    "vbmeta.img": "3eda185f79406e99bdd6e5dd5084f803e1bbd21b21c69c9371c43cf2ab0816e3",
    "vbmeta_system.img": "d73f6b21387886317d7abcd7f2dd3018fbfdad50e9cc7ea58d35a380db01feb5",
    "boot.img": "6a8f5c91e199b844c4dc3dfc88accb99ffc2c0df9628f5ab86ea9fb6a92b04f3",
    "init_boot.img": "2b71e1edf054e95ef4a322b480cfecaba3a063c78bb07021fe4604d2b5f4ded4",
}
AVR_CN_ORIGINAL = {"product": "avr", "sku": "XT2611-1", "cid": "0x000b", "ro.carrier": "retcn"}


def avr_fingerprint_matches(fingerprint, variant, build=None):
    parts = fingerprint.strip().split("/")
    return (len(parts) >= 5 and parts[1].casefold() == variant
            and parts[2].split(":")[0].casefold() == "avr"
            and (build is None or parts[3].casefold() == build.casefold())
            and fingerprint.endswith(":user/release-keys"))


def storage_capacity_gb(ufs_value):
    """Read reported UFS capacity for diagnostics; not a firmware compatibility approval.

    Accept typical bootloader forms like '256GB vendor', '512 GB', '1TB'.
    Refuse ambiguous or nonpositive data instead of guessing a storage layout.
    """
    match = re.match(r"(?i)^\s*(\d+(?:\.\d+)?)\s*(GB|TB)\b", str(ufs_value or ""))
    if not match:
        return None
    amount = float(match.group(1))
    if not amount.is_integer() or amount <= 0:
        return None
    value = int(amount) * (1024 if match.group(2).upper() == "TB" else 1)
    return value if 32 <= value <= 16384 else None


def reference_storage_check(props, purpose):
    """Pinned 512 GB reference manifests have no validated 256 GB GPT/layout.

    Other storage sizes can be diagnosed and used by generic format workflows
    that pass their normal model/firmware checks; do not silently cross-flash
    a reference GPT made for the only hardware-tested storage configuration.
    """
    capacity = storage_capacity_gb(props.get("ufs"))
    if capacity != 512:
        detail = f"{capacity} GB" if capacity else "unknown"
        raise ValueError(
            f"{purpose}: detected UFS {detail}; the pinned experimental firmware "
            "profile was validated on 512 GB only. Other storage variants are "
            "supported for read-only diagnostics and may use separately verified "
            "exact-model stock XML workflows. Do not force this 512 GB GPT/layout "
            "onto unvalidated storage. Collect the actual partition layout first."
        )
    return True


def avr_restore_identity(props, ril):
    """Only the studied XT2611-1 512 GB Global -> original China profile."""
    if props.get("ro.carrier", "").casefold() != "teleu":
        raise ValueError("The restoration profile requires the source teleu channel.")
    source = dict(AVR_CN_ORIGINAL, **{"ro.carrier": "teleu"})
    relock_identity(props, source, "oem lock")
    if not re.match(r"(?i)^SM8845(?:\s|$)", props.get("cpu", "").strip()):
        raise ValueError("Restoration profile requires the studied SM8845 hardware.")
    reference_storage_check(props, "China restoration")
    if not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_g"):
        raise ValueError("Source Global AVR fingerprint not established.")
    if any(type(ril.get(i)) is not int or not 0 <= ril[i] <= 5 for i in (0, 2)):
        raise ValueError("RIL locations 0 and 2 must be readable and no higher than reference AVB index 5.")
    return True


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def avr_restore_plan(manifest_hash, model, active, vb, legacy):
    if manifest_hash != AVR_CN_MANIFEST or model.casefold() != "avr_cn" or vb != "normal" or legacy:
        raise ValueError("Use the exact reference China flashfile, normal vbmeta and legacy skip OFF.")
    if len(active) != 63 or sum(s["operation"] == "flash" for s in active) != 51:
        raise ValueError("Complete 63-operation / 51-image reference sequence required.")
    if any(s["operation"].startswith("reboot") for s in active):
        raise ValueError("Reference restoration must remain in Fastboot after completion.")
    if not {"userdata", "metadata"}.issubset({s["partition"] for s in active if s["operation"] == "erase"}):
        raise ValueError("Reference restoration must include the stock data erase operations.")


def rollback_warning(output):
    return bool(re.search(r"(?im)anti[\s-]*rollback.{0,80}downgrade|rollback.{0,80}(?:downgrade|index.{0,30}(?:too low|lower))", output or ""))


def avr_restored_target(props):
    relock_identity(props, AVR_CN_ORIGINAL, "oem lock")
    if not re.match(r"(?i)^SM8845(?:\s|$)", props.get("cpu", "").strip()):
        raise ValueError("Restored device CPU does not match the reference profile.")
    reference_storage_check(props, "Restored China reference")
    if not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_cn", AVR_CN_BUILD):
        raise ValueError("Restored China build fingerprint not established.")
    if not any(re.fullmatch(r"enforcing(?:\s*\(0\))?", props.get(k, "").strip(), re.I)
               for k in ("verity-state", "verity-mode", "verity", "ro.boot.veritymode")):
        raise ValueError("Explicit enforcing verity is required for restoration relock.")
    return True


# Reference files supplied for A171WWH.15-43. A matching hash identifies
# the examined file, not its manufacturer authenticity or device trust.
AVR_GLOBAL_MANIFEST = "d6eaa212a254665898892d749ff6491f15cc9bfa1d4e200b20e3c68763319c69"
AVR_GLOBAL_BUILD = "A171WWH.15-43"
AVR_GLOBAL_CRITICAL = {
    "gpt.bin": "1bbb464816fb1ad1216a48f9a2453faf0fba20bafcb352d1cef96d8dabe889f5",
    "bootloader.img": "4873a1dc55342b255e6d73ad98ae0623e266beb724b20377cae8f0241514c562",
    "vbmeta.img": "12e0812d1160031c608e18836d1ceaa6973caed5e75d0470a9f14c16ca59a852",
    "vbmeta_system.img": "1fe1ba71e92c68f6115f4aebb2a65318a08f1e8a33dad74e34eb25a351ec43ad",
    "boot.img": "c7b26773ae76da32b4b12e15e664ef82f5b7c917b4cb3f7dcf217ab4247a1db6",
    "init_boot.img": "60cef38f1ec2c35afd0bf58ffccb61dab3feef22e6851f8e14bc682ffff5d124",
    "radio.img": "1632bfbc75d0eddb0afbf03ccdfb291132983cb3cde05a95997b7aea138b366d",
}
AVR_CN_SUPER = 26 * 1024**3
AVR_GLOBAL_SUPER = 20 * 1024**3
AVR_SPARSE_LIMIT = 256 * 1024**2


def avr_global_identity(props, ril):
    """Match the exact studied source, not a general cross-region allowlist."""
    relock_identity(props, AVR_CN_ORIGINAL, "oem lock")
    if not re.match(r"(?i)^SM8845(?:\s|$)", props.get("cpu", "").strip()):
        raise ValueError("Global conversion requires SM8845.")
    reference_storage_check(props, "Global conversion")
    if props.get("radio", "").casefold() != "prc":
        raise ValueError("Source PRC radio hardware not established.")
    if not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_cn", AVR_CN_BUILD):
        raise ValueError("Source must be the exact reference China build.")
    if props.get("snapshot-update-status", "").casefold() != "none":
        raise ValueError("Pending or unknown snapshot update state.")
    if props.get("current-slot", "").strip().casefold() not in {"a", "b", "_a", "_b"}:
        raise ValueError("Active slot could not be established.")
    if any(type(ril.get(i)) is not int or ril[i] != 5 for i in (0, 2)):
        raise ValueError("Fresh RIL locations 0 and 2 must match reference index 5.")
    return True


def avr_global_refresh_identity(props, ril, super_size):
    """Exact already-Global AVR source; not a generic variant-name override.

    This cannot verify signed boot under a locked bootloader or second-slot
    integrity. It only gates an explicitly unlocked, same-build full reflash.
    """
    relock_identity(props, dict(AVR_CN_ORIGINAL, **{"ro.carrier": "teleu"}), "oem lock")
    if not re.match(r"(?i)^SM8845(?:\s|$)", props.get("cpu", "").strip()):
        raise ValueError("Global refresh requires reference Qualcomm SM8845 hardware.")
    reference_storage_check(props, "Global refresh")
    if props.get("radio", "").casefold() != "prc":
        raise ValueError("Global refresh hardware radio is not PRC.")
    if not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_g", AVR_GLOBAL_BUILD):
        raise ValueError("Global refresh requires the exact already-installed Global build.")
    if not props.get("version-bootloader", "").casefold().startswith("mbm-3.0-avr_g-"):
        raise ValueError("Expected Global-region bootloader not established.")
    if not any(re.fullmatch(r"enforcing(?:\s*\(0\))?", props.get(k, "").strip(), re.I)
               for k in ("verity-state", "verity-mode", "verity", "ro.boot.veritymode")):
        raise ValueError("Global refresh requires enforcing verity.")
    if props.get("snapshot-update-status", "").casefold() != "none":
        raise ValueError("Pending or unknown snapshot update state.")
    if props.get("current-slot", "").strip().casefold() not in {"a", "b", "_a", "_b"}:
        raise ValueError("Global refresh active slot unknown.")
    if super_size != AVR_GLOBAL_SUPER:
        raise ValueError("Global refresh requires existing 20 GiB super partition.")
    if any(type(ril.get(i)) is not int or ril[i] != 5 for i in (0, 2)):
        raise ValueError("Global refresh requires reference RIL #0 and #2 equal to 5.")
    return True


def avr_global_plan(manifest_hash, model, active, vb, legacy):
    if manifest_hash != AVR_GLOBAL_MANIFEST or model.casefold() != "avr_g" or vb != "normal" or legacy:
        raise ValueError("Use exact Global flashfile.xml, normal vbmeta, legacy Safe Skip OFF.")
    if len(active) != 52 or sum(s["operation"] == "flash" for s in active) != 40:
        raise ValueError("Complete 52-operation / 40-image Global reference sequence required.")
    flashes = [s for s in active if s["operation"] == "flash"]
    if [(s["partition"], s["filename"]) for s in flashes[:2]] != [("partition", "gpt.bin"), ("bootloader", "bootloader.img")]:
        raise ValueError("Reference GPT and bootloader must precede other images.")
    if [s["filename"] for s in flashes if s["partition"] == "super"] != [f"super.img_sparsechunk.{i}" for i in range(26)]:
        raise ValueError("All 26 ordered Global super chunks are required.")
    if not {"userdata", "metadata"}.issubset({s["partition"] for s in active if s["operation"] == "erase"}):
        raise ValueError("Full reference userdata and metadata erase is required.")
    if any(s["operation"].startswith("reboot") for s in active):
        raise ValueError("Reference conversion must remain in Fastboot.")


def sparse_expanded_size(path, capacity):
    """Check Android sparse structure and expanded logical extent without expanding it."""
    path = Path(path)
    length = path.stat().st_size
    with path.open("rb") as f:
        head = f.read(28)
        if len(head) != 28:
            raise ValueError("Truncated sparse header")
        magic, major, minor, hsize, csize, block, total, count, _ = struct.unpack("<I4H4I", head)
        if (magic != 0xed26ff3a or major != 1 or hsize < 28 or csize < 12
                or not block or block % 4 or total * block > capacity
                or not total or not count or hsize > length or count > (length-hsize)//csize):
            raise ValueError("Invalid sparse header or expanded size exceeds target capacity")
        f.seek(hsize)
        blocks = 0
        for _ in range(count):
            chunk = f.read(csize)
            if len(chunk) != csize:
                raise ValueError("Truncated sparse chunk header")
            kind, _, num, size = struct.unpack_from("<2H2I", chunk)
            payload = {0xcac1: num * block, 0xcac2: 4, 0xcac3: 0, 0xcac4: 4}.get(kind)
            if payload is None or size != csize + payload or (kind == 0xcac4 and num != 0):
                raise ValueError("Malformed sparse chunk")
            blocks += num
            if blocks > total or f.tell() + payload > length:
                raise ValueError("Sparse chunk exceeds declared image extent")
            f.seek(payload, 1)
        if blocks != total or f.tell() != length:
            raise ValueError("Sparse extent or file length mismatch")
    return total * block


def fastboot_numeric(output, key):
    matches = re.findall(r"(?im)^\s*(?:\(bootloader\)\s*)?" + re.escape(key) + r":\s*(0x[0-9a-f]+|[0-9]+)\s*$", output)
    values = {int(x, 16 if x.lower().startswith("0x") else 10) for x in matches}
    if len(values) != 1:
        raise ValueError(f"Missing or ambiguous {key}")
    return values.pop()


def reject_nonoriginal_avr_relock(props):
    # Do not allow a mutable carrier string alone to make a converted
    # PRC phone look like original stock, even after application restart.
    if (props.get("product", "").casefold() in {"avr", "avr_cn", "avr_g"} and
            (props.get("sku", "").upper() == "XT2611-1" or props.get("radio", "").casefold() == "prc"
             or props.get("cid", "").casefold() == "0x000b")):
        if (props.get("ro.carrier", "").casefold() != "retcn" or
                not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_cn")):
            raise ValueError("PRC AVR Global relock requires observed Global ADB boot followed by fresh Fastboot verification.")


def fresh_global_adb_receipt(adb_devices, serial, boot, fingerprint, carrier, locked, slot):
    """Observe the running Global build via authorized ADB, without trusting past app sessions.

    This is an ephemeral boot observation only. It cannot prove flashing completeness,
    partition signatures, bootloader manufacturer trust, or locked-boot compatibility.
    """
    states = [(parts[0], parts[1]) for line in adb_devices.splitlines()
              if len(parts := line.strip().split()) >= 2
              and parts[1] in ("device", "unauthorized", "offline")]
    active_slot = slot.strip().casefold().lstrip("_")
    if (states != [(serial, "device")] or boot.strip() != "1" or locked.strip() != "0"
            or carrier.strip().casefold() != "teleu" or active_slot not in ("a", "b")
            or not avr_fingerprint_matches(fingerprint.strip(), "avr_g", AVR_GLOBAL_BUILD)):
        raise ValueError("Exactly one authorized ADB device, boot completed, exact Global build, teleu, unlocked state and active slot required.")
    return {"profile": "avr_global", "source": "fresh_adb", "boot_verified": True,
            "boot_slot": active_slot, "boot_logged": True}


def global_relock_receipt_valid(receipt):
    return (isinstance(receipt, dict) and receipt.get("profile") == "avr_global"
            and receipt.get("boot_verified") is True and receipt.get("boot_slot") in {"a", "b"})


def avr_global_relock_target(props, ril, super_size, receipt, command):
    """Experimental exception; booting unlocked is NOT proof of bootability locked."""
    if not global_relock_receipt_valid(receipt) or command != "oem lock":
        raise ValueError("Global relock requires observed exact Global Android boot and oem lock.")
    relock_identity(props, dict(AVR_CN_ORIGINAL, **{"ro.carrier": "teleu"}), command)
    if not re.match(r"(?i)^SM8845(?:\s|$)", props.get("cpu", "").strip()):
        raise ValueError("Global relock CPU differs from reference.")
    reference_storage_check(props, "Global relock")
    if props.get("radio", "").casefold() != "prc":
        raise ValueError("PRC radio identity not established.")
    if not avr_fingerprint_matches(props.get("ro.build.fingerprint", ""), "avr_g", AVR_GLOBAL_BUILD):
        raise ValueError("Expected Global build not established.")
    if not any(re.fullmatch(r"enforcing(?:\s*\(0\))?", props.get(k, "").strip(), re.I)
               for k in ("verity-state", "verity-mode", "verity", "ro.boot.veritymode")):
        raise ValueError("Explicit enforcing verity required.")
    if (props.get("snapshot-update-status", "").casefold() != "none"
            or props.get("current-slot", "").strip().lower().lstrip("_") != receipt["boot_slot"]):
        raise ValueError("Snapshot state or active slot differs from observed Android boot.")
    if super_size != AVR_GLOBAL_SUPER or any(type(ril.get(i)) is not int or ril[i] != 5 for i in (0, 2)):
        raise ValueError("Global relock requires reference 20 GiB super and RIL 0/2 = 5.")
    return ("oem", "lock")


def manual_lock_chipset(props):
    """Classify reported processor markers; unknown is NOT proof of non-MediaTek."""
    hw = " ".join(props.get(k, "") for k in
                  ("cpu", "chipset", "processor", "platform", "soc", "ro.board.platform", "ro.hardware")).casefold()
    if re.search(r"mediatek|\bmtk\b|dimensity|helio|kompanio|\bmt[0-9]{4}[a-z]?\b", hw):
        return "mediatek"
    if re.search(r"qualcomm|snapdragon|\b(?:sm|msm|sdm)[0-9]{4}\b", hw):
        return "qualcomm"
    return "unidentified"


def manual_lock_action(props, command):
    """Explicit manual action: block detected MediaTek, not unrecognized CPUs.

    No firmware region, CID, rollback, patch, partition, or flash-session gates.
    An unrecognized processor remains a hardware risk; confirmation warns.
    """
    commands = {"oem lock": ("oem", "lock"), "flashing lock": ("flashing", "lock")}
    if command not in commands:
        raise ValueError("Select a supported manual lock command.")
    if props.get("is-userspace", "").strip().casefold() != "no":
        raise ValueError("Use bootloader Fastboot, not userspace Fastbootd or an unknown mode.")
    if manual_lock_chipset(props) == "mediatek":
        raise ValueError("MediaTek manual bootloader locking is disabled.")
    if bootloader_state(props) == "LOCKED":
        raise ValueError("Bootloader already reports locked; no lock command needed.")
    return commands[command]


def locked_boot_report(props):
    """Sanitized, read-only property summary; does not attest manufacturer trust."""
    keys = ("sys.boot_completed", "ro.boot.flash.locked", "ro.boot.verifiedbootstate",
            "ro.build.fingerprint", "ro.carrier", "ro.boot.slot_suffix")
    values = {}
    for key in keys:
        val = str(props.get(key, "")).strip()
        values[key] = val[:180] if re.fullmatch(r"[A-Za-z0-9_./:-]{0,180}", val) else "INVALID"
    booted = values["sys.boot_completed"] == "1"
    locked = values["ro.boot.flash.locked"] == "1"
    green = values["ro.boot.verifiedbootstate"].casefold() == "green"
    matched = (avr_fingerprint_matches(values["ro.build.fingerprint"], "avr_g", AVR_GLOBAL_BUILD)
               and values["ro.carrier"].casefold() == "teleu")
    status = ("PASS: Android reports booted, locked and green Verified Boot"
              if booted and locked and green else "NOT VERIFIED: see property values")
    target = "MATCH: studied Global A171WWH.15-43 / teleu" if matched else "NOT MATCHED: exact Global reference"
    return "\n".join((
        "MotoFlasher by Kards — Read-only Locked-Boot Verification",
        f"Result: {status}", f"Reference: {target}",
        *[f"{key}: {values[key] or '(empty)'}" for key in keys],
        "",
        "This is an Android property report, not a manufacturer signature attestation.",
        "A single successful locked boot does not verify slot B, OTA, or other devices."
    ))


def direct_patch(props):
    for key in ("ro.build.version.security_patch", "security-patch", "version-security-patch", "system-security-patch"):
        value = props.get(key, "")
        if re.fullmatch(r"20\d{2}-\d{2}-\d{2}", value) and parse_security_patch_tuple(value):
            return value
    return ""


def fastboot_mode_hint(mode, locked):
    """One-line user guidance; a connection mode is not a bootloader lock state."""
    if mode == "ADB":
        return "Android (ADB) connected — use Enter Fastboot (ADB) before manual bootloader actions."
    if mode == "FASTBOOT":
        if locked == "LOCKED":
            return "FASTBOOT connected — bootloader already LOCKED; no relock command needed."
        if locked == "UNLOCKED":
            return "FASTBOOT connected — manual lock requires separate confirmation and may brick the device."
        return "FASTBOOT connected — bootloader lock state unknown; inspect before locking."
    if mode == "RECONNECTING":
        return "Device changing modes — Refresh Device after the transition."
    return "No bootloader Fastboot connection shown — use Refresh Device or enter Fastboot on the phone."


def fastboot_serials(output):
    """Parse Fastboot's device list, not arbitrary status/log lines."""
    serials = []
    for line in output.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1].casefold() in ("fastboot", "fastbootd"):
            if parts[0] not in serials:
                serials.append(parts[0])
    return serials


def avb_system_patches(path):
    """Read system patch property descriptors from a standalone AVB0 image (metadata only)."""
    try:
        with Path(path).open("rb") as f:
            header = f.read(256)
            if len(header) != 256 or header[:4] != b"AVB0":
                return set()
            auth, aux = struct.unpack_from(">QQ", header, 12)
            offset, size = struct.unpack_from(">QQ", header, 96)
            if size > 4 * 1024 * 1024 or offset + size > aux:
                return set()
            f.seek(256 + auth + offset)
            data = f.read(size)
        if len(data) != size:
            return set()
        patches, i = set(), 0
        while i < len(data):
            if i + 16 > len(data):
                return set()
            tag, following = struct.unpack_from(">QQ", data, i)
            end = i + 16 + following
            if end > len(data) or following % 8:
                return set()
            if tag == 0 and following >= 16:
                klen, vlen = struct.unpack_from(">QQ", data, i + 16)
                start = i + 32
                if start + klen + 1 + vlen + 1 > end:
                    return set()
                key = data[start:start+klen]
                value_start = start + klen + 1
                value = data[value_start:value_start+vlen]
                if data[start+klen] != 0 or data[value_start+vlen] != 0:
                    return set()
                if key in (b"com.android.build.system.security_patch", b"ro.build.version.security_patch"):
                    decoded = value.decode("ascii", errors="ignore")
                    if direct_patch({"security-patch": decoded}):
                        patches.add(decoded)
            i = end
        return patches
    except (OSError, OverflowError, ValueError, struct.error):
        return set()


def infer_carrier(folder, manifest):
    pattern = r"(?<![a-zA-Z0-9])(" + "|".join(COMMON_CARRIERS) + r")(?![a-zA-Z0-9])"
    found = {m.lower() for m in re.findall(pattern, f"{Path(folder).name} {manifest}", re.I)}
    return next(iter(found)) if len(found) == 1 else ""


def parse_ril(output):
    result = {}
    for match in re.finditer(r"(?im)^\s*(?:\(bootloader\)\s*)?RIL\s*#(\d+)\s*=\s*(0x[0-9a-f]+|[0-9]+)\s*$", output):
        idx, value = match.groups()
        result[int(idx)] = int(value, 16 if value.lower().startswith('0x') else 10)
    return result


def redact_log_line(line):
    line = re.sub(r"(?i)((?:\(bootloader\)\s*)?(?:serialno|imei2?|esimid|meid|iccid|uid|chipid)(?:/[^:\s]+)?\s*:\s*)[^\r\n]*", r"\1[REDACTED]", line)
    line = re.sub(r"(?i)(\s-s\s+)\S+", r"\1[REDACTED]", line)
    line = re.sub(r"(?i)^\s*\S+\s+(fastbootd?|device|unauthorized|offline)\s*$", r"[REDACTED] \1", line)
    line = re.sub(r"(?i)(Detected Fastboot device: |Connected ADB device: )\S+", r"\1[REDACTED]", line)
    return line


def image_checksum(path, expected, cancel):
    if not expected:
        return "No MD5"
    if not re.fullmatch(r"[0-9a-fA-F]{32}", expected):
        return "MD5 INVALID"
    try:
        h = hashlib.md5()
        with Path(path).open('rb') as f:
            while not cancel.is_set():
                chunk = f.read(1024 * 1024)
                if not chunk:
                    return "MD5 OK" if h.hexdigest().lower() == expected.lower() else "MD5 FAILED"
                h.update(chunk)
    except OSError:
        return "MD5 FAILED (read error)"
    return "Canceled"


def flash_preflight(device_patch, firmware_patch, device_source, firmware_source, product, model, vb_mode, skip):
    if not product or not model or product.casefold() != model.casefold():
        raise ValueError("Firmware XML phone_model must exactly match the connected Fastboot product; no filename guesses.")
    if device_source not in ("device", "adb-cache") or firmware_source not in ("explicit XML", "AVB system property"):
        raise ValueError("Live flashing requires a directly reported device patch (or ADB cache) and an explicit firmware XML or AVB system security patch. Estimates are preview only.")
    d, f = parse_security_patch_tuple(device_patch), parse_security_patch_tuple(firmware_patch)
    if not d or not f or f < d:
        raise ValueError("Unknown or older firmware security patch: live flash blocked. Dates are not rollback indexes.")
    if vb_mode != "normal" or skip:
        raise ValueError("Stock live flashing requires normal vbmeta and ARB skip off. Use experimental legacy mode only on an explicitly unlocked device.")



def adb_device_states(output):
    """Parse adb devices, preserving unauthorized/offline states and rejecting ambiguity."""
    devices = []
    for line in str(output or "").splitlines():
        fields = line.strip().split()
        if len(fields) >= 2 and fields[1] in {
            "device", "unauthorized", "offline", "recovery", "sideload"
        } and TOKEN.fullmatch(fields[0]):
            devices.append((fields[0], fields[1]))
    return list(dict.fromkeys(devices))


class MotoFlasherApp:
    """Native Windows Tkinter GUI for Motorola & Lenovo Fastboot Flashing."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1260x760")
        self.root.minsize(1100, 680)
        self.root.configure(bg="#f0f0f0")

        self._set_window_icon()

        self.base_dir = _app_base_dir()
        self.logs_dir = self.base_dir / "Logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.patch_cache_path = self.logs_dir / "device_patches_v1_1.json"
        self.device_patch_cache = self._load_patch_cache()

        self.is_flashing = False
        self.abort_requested = False
        self.refresh_busy = False
        self._poll_after_id = None
        self._pending_read = None
        self.quick_busy = False
        self.device_patch_source = "unknown"
        self.fw_patch_source = "unknown"
        self.loaded_xml = None
        self.last_device_props = {}
        self.relock_session_blocks = set()
        self.restoration_receipts = {}
        self.device_ril = {}
        self._reconnect = None
        self._manual_profile = False
        self._manual_patch = None
        self._checksum_cancel = threading.Event()
        self._checksum_generation = 0
        self._checksum_results = {}
        self._checksum_busy = False
        self.fw_model = ""

        self.adb_path = self._resolve_tool("adb.exe", "adb")
        self.fastboot_path = self._resolve_tool("fastboot.exe", "fastboot")
        self.session_log_path = self._create_session_log()

        # Device state variables
        self.conn_mode = "OFFLINE"
        self.device_serial = "N/A"
        self.device_codename = "N/A"
        self.device_slot = "N/A"
        self.device_carrier = "N/A"
        self.device_cid = "N/A"
        self.device_sec_patch = "N/A"
        self.device_bl_state = "UNKNOWN"
        self.last_logged_device_key = None
        self.detected_fastboot_path = None

        # Firmware & queue state
        self.fw_folder_var = tk.StringVar(value="")
        self.fastboot_bin_var = tk.StringVar(value=str(self.fastboot_path))
        self.xml_profile_var = tk.StringVar(value="flashfile.xml")
        self.arb_safe_var = tk.BooleanVar(value=False)
        self.vbmeta_mode_var = tk.StringVar(value="normal")
        self.dry_run_var = tk.BooleanVar(value=True)
        self.enforce_md5_var = tk.BooleanVar(value=True)
        self.stop_on_error_var = tk.BooleanVar(value=True)
        self.carrier_select_var = tk.StringVar(value="")
        self.relock_cmd_var = tk.StringVar(value="oem lock")
        self.unlock_key_var = tk.StringVar(value="")
        self.unlock_display_var = tk.StringVar(value="")
        self.unlock_reveal_var = tk.BooleanVar(value=False)
        self.queue_filter_var = tk.StringVar(value="")
        self.checksum_summary_var = tk.StringVar(value="MD5: no firmware")

        self.fw_carrier_var = tk.StringVar(value="FW Carrier: Unknown")
        self.fw_patch_var = tk.StringVar(value="FW Patch: Unknown")
        self.queue_summary_var = tk.StringVar(value="0 of 0 steps enabled")
        self.status_bar_var = tk.StringVar(value="Ready.")
        self.manual_lock_hint_var = tk.StringVar(value=fastboot_mode_hint("OFFLINE", "UNKNOWN"))
        self.progress_pct_var = tk.StringVar(value="Idle (0%)")

        self.unlock_data_clean = ""
        self.raw_steps = []
        self.steps = []

        self._init_styles()
        self._init_menu()
        self._init_ui()
        self._update_prereq_badges()

        self._log(f"MotoFlasher by Kards v{VERSION} initialized (AVR regional flashing / manual Qualcomm lock / locked-boot ADB verification).", "info")
        self._log(f"Session Log: {self.session_log_path}", "info")
        self._log(f"Fastboot: {self.fastboot_path}", "info")
        self._log(
            "First-Time Setup: Settings -> About -> Device identifiers -> Tap Build number 7x -> Enable OEM Unlocking & USB Debugging.",
            "info",
        )

        self.root.protocol("WM_DELETE_WINDOW", self._request_close)
        self.root.after(150, lambda: self._refresh_device_worker(silent=False))

    def _set_window_icon(self) -> None:
        try:
            ico_path = _resource_path("motoflasher.ico")
            if ico_path.exists():
                self.root.iconbitmap(default=str(ico_path))
        except Exception:
            pass

    def _init_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("vista")
        except tk.TclError:
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
        style.configure("TLabelframe", background="#f0f0f0")
        style.configure("TLabelframe.Label", background="#f0f0f0", foreground="#003366", font=("Segoe UI", 9, "bold"))
        style.configure("Treeview", font=("Consolas", 9), rowheight=21)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _load_patch_cache(self) -> dict:
        try:
            if self.patch_cache_path.exists():
                data = json.loads(self.patch_cache_path.read_text(encoding="utf-8"))
                return {k: v for k, v in data.items() if isinstance(v, str) and re.fullmatch(r"20\d{2}-\d{2}-\d{2}", v) and parse_security_patch_tuple(v)} if isinstance(data, dict) else {}
        except Exception:
            pass
        return {}

    def _save_patch_cache(self) -> None:
        try:
            tmp = self.patch_cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.device_patch_cache, indent=2), encoding="utf-8")
            tmp.replace(self.patch_cache_path)
        except OSError:
            pass

    def _resolve_tool(self, win_name: str, unix_name: str) -> str:
        candidates = [
            _app_base_dir() / win_name,
            _app_base_dir() / "platform-tools" / win_name,
            Path("C:/adb") / win_name,
            Path("C:/platform-tools") / win_name,
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        found = shutil.which(win_name) or shutil.which(unix_name)
        return found if found else win_name

    def _create_session_log(self) -> Path:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = self.logs_dir / f"MotoFlasher_Log_{stamp}.txt"
        try:
            path.write_text(f"=== MotoFlasher by Kards v{VERSION} Session Log (stock XML revision) ===\n", encoding="utf-8")
        except OSError:
            pass
        return path

    def _log(self, message: str, tag: str = "stdout") -> None:
        message = redact_log_line(message)
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}"

        def _append():
            if hasattr(self, "console_text"):
                self.console_text.configure(state="normal")
                self.console_text.insert("end", line + "\n", tag)
                self.console_text.see("end")
                self.console_text.configure(state="disabled")
            self.status_bar_var.set(message[:130])

        try:
            self.root.after(0, _append)
        except Exception:
            pass

        try:
            with self.session_log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def _init_menu(self) -> None:
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Select Firmware Folder...", command=self.browse_firmware_folder)
        file_menu.add_command(label="Load Custom XML...", command=self.load_custom_xml_dialog)
        file_menu.add_command(label="Download Stock Firmware...", command=self.open_download_fw_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Save Console Log As...", command=self.save_log_as)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._request_close)
        menubar.add_cascade(label="File", menu=file_menu)

        dev_menu = tk.Menu(menubar, tearoff=0)
        dev_menu.add_command(label="Refresh Device", command=lambda: self._refresh_device_worker(silent=False))
        dev_menu.add_command(label="Read Device Info (getvar all)", command=lambda: self._run_quick_cmd(["getvar", "all"]))
        dev_menu.add_command(label="Read Hardware Info (oem hw)", command=lambda: self._run_quick_cmd(["oem", "hw"]))
        dev_menu.add_separator()
        dev_menu.add_command(label="Reboot to System", command=lambda: self._run_quick_cmd(["reboot"]))
        dev_menu.add_command(label="Reboot to Bootloader", command=self.reboot_to_bootloader)
        dev_menu.add_command(label="Reboot to FastbootD", command=lambda: self._run_quick_cmd(["reboot", "fastboot"]))
        dev_menu.add_command(label="Reboot to Recovery", command=lambda: self._run_quick_cmd(["reboot", "recovery"]))
        dev_menu.add_separator()
        dev_menu.add_command(label="Fix Fastboot Stuck (fb_mode_clear)", command=lambda: self._run_quick_cmd(["oem", "fb_mode_clear"]))
        dev_menu.add_command(label="Erase Modemst 1 / 2...", command=self.erase_modemst_dialog)
        menubar.add_cascade(label="Device", menu=dev_menu)

        tools_menu = tk.Menu(menubar, tearoff=0)
        tools_menu.add_command(label="Install ADB & Fastboot (Platform-Tools)", command=self.install_adb_fastboot)
        tools_menu.add_command(label="Install Motorola Mobile USB Drivers", command=self.install_moto_drivers)
        tools_menu.add_separator()
        tools_menu.add_command(label="First-Time Setup Guide...", command=self.show_setup_guide)
        tools_menu.add_command(label="Open Motorola Unlock Portal...", command=self.open_unlock_portal)
        menubar.add_cascade(label="Tools", menu=tools_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="First-Time Setup Guide", command=self.show_setup_guide)
        help_menu.add_command(label="About MotoFlasher by Kards", command=self.show_about_dialog)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.root.config(menu=menubar)

    def _init_ui(self) -> None:
        # Top Toolbar matching image_a5e65d.jpg
        toolbar = tk.Frame(self.root, bg="#f0f0f0", bd=1, relief="raised", padx=6, pady=4)
        toolbar.pack(fill="x")

        tb_buttons = [
            ("Refresh Device", lambda: self._refresh_device_worker(silent=False)),
            ("Select FW Folder", self.browse_firmware_folder),
            ("Download FW", self.open_download_fw_dialog),
            ("getvar all", lambda: self._run_quick_cmd(["getvar", "all"])),
            ("oem hw", lambda: self._run_quick_cmd(["oem", "hw"])),
            ("Reboot Bootloader", self.reboot_to_bootloader),
            ("Reboot FastbootD", lambda: self._run_quick_cmd(["reboot", "fastboot"])),
            ("Fix Fastboot Stuck", lambda: self._run_quick_cmd(["oem", "fb_mode_clear"])),
            ("Install ADB/Fastboot", self.install_adb_fastboot),
            ("Moto USB Drivers", self.install_moto_drivers),
        ]
        for idx, (label, cmd) in enumerate(tb_buttons):
            if idx in (3, 8):
                tk.Frame(toolbar, width=1, bg="#c8c8c8").pack(side="left", fill="y", padx=5, pady=1)
            ttk.Button(toolbar, text=label, command=cmd).pack(side="left", padx=2)

        # Device Telemetry Strip
        dev_strip = tk.Frame(self.root, bg="#ffffff", bd=1, relief="sunken", padx=10, pady=5)
        dev_strip.pack(fill="x", padx=8, pady=(6, 3))

        self.lbl_conn = self._make_telemetry_pair(dev_strip, "Connection:", "OFFLINE", "#c50f1f")
        self.lbl_serial = self._make_telemetry_pair(dev_strip, "Serial:", "N/A", "#107c10")
        self.lbl_codename = self._make_telemetry_pair(dev_strip, "Codename:", "N/A", "#111111")
        self.lbl_slot = self._make_telemetry_pair(dev_strip, "Slot:", "N/A", "#111111")
        self.lbl_carrier = self._make_telemetry_pair(dev_strip, "Carrier:", "N/A", "#5b21b6")
        self.lbl_cid = self._make_telemetry_pair(dev_strip, "CID:", "N/A", "#111111")
        self.lbl_sec_patch = self._make_telemetry_pair(dev_strip, "Sec Patch:", "Click to Set", "#005a9e", clickable=True)
        self.lbl_bl = self._make_telemetry_pair(dev_strip, "Bootloader:", "UNKNOWN", "#b45309")

        detail_strip = tk.Frame(self.root, bg="#ffffff", padx=10, pady=3)
        detail_strip.pack(fill="x", padx=8, pady=(0, 3))
        self.lbl_model = self._make_telemetry_pair(detail_strip, "SKU:", "N/A", "#111111")
        self.lbl_variant = self._make_telemetry_pair(detail_strip, "Variant:", "N/A", "#111111")
        self.lbl_android = self._make_telemetry_pair(detail_strip, "Android:", "N/A", "#111111")
        self.lbl_ril = self._make_telemetry_pair(detail_strip, "RIL 0 / 2:", "Unknown", "#111111")
        self.lbl_storage = self._make_telemetry_pair(detail_strip, "UFS:", "Unknown", "#111111")
        self.lbl_super = self._make_telemetry_pair(detail_strip, "Super:", "Unknown", "#111111")
        self.lbl_battery = self._make_telemetry_pair(detail_strip, "Battery:", "Unknown", "#111111")
        # First-Time Setup & Environment Prerequisites Banner
        setup_bar = tk.Frame(self.root, bg="#fffbeb", highlightbackground="#d6c289", highlightthickness=1, padx=10, pady=4)
        setup_bar.pack(fill="x", padx=8, pady=(0, 6))

        tk.Label(
            setup_bar,
            text="First-Time Setup: Settings -> About -> Device identifiers (Tap Build number 7x) -> OEM Unlocking & USB Debugging |",
            bg="#fffbeb",
            fg="#78350f",
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left")

        tk.Label(setup_bar, text=" ADB/Fastboot: ", bg="#fffbeb", fg="#222222", font=("Segoe UI", 8)).pack(side="left")
        self.lbl_adb_status = tk.Label(setup_bar, text="CHECKING", bg="#fffbeb", fg="#107c10", font=("Segoe UI", 8, "bold"))
        self.lbl_adb_status.pack(side="left")

        tk.Label(setup_bar, text="   Moto USB Driver: ", bg="#fffbeb", fg="#222222", font=("Segoe UI", 8)).pack(side="left")
        self.lbl_driver_status = tk.Label(setup_bar, text="CHECKING", bg="#fffbeb", fg="#107c10", font=("Segoe UI", 8, "bold"))
        self.lbl_driver_status.pack(side="left")

        ttk.Button(setup_bar, text="Install Moto USB Drivers", command=self.install_moto_drivers).pack(side="right", padx=2)
        ttk.Button(setup_bar, text="Install ADB & Fastboot", command=self.install_adb_fastboot).pack(side="right", padx=2)
        ttk.Button(setup_bar, text="Setup Guide", command=self.show_setup_guide).pack(side="right", padx=2)

        # Main Two-Column Workspace
        workspace = tk.Frame(self.root, bg="#f0f0f0")
        workspace.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        workspace.columnconfigure(0, weight=13)
        workspace.columnconfigure(1, weight=10)
        workspace.rowconfigure(0, weight=1)

        left_col = tk.Frame(workspace, bg="#f0f0f0")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        left_col.rowconfigure(1, weight=1)
        left_col.columnconfigure(0, weight=1)

        right_col = tk.Frame(workspace, bg="#f0f0f0")
        right_col.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        right_col.rowconfigure(3, weight=1)
        right_col.columnconfigure(0, weight=1)

        # 1. Stock Firmware & XML Profile
        sec1 = ttk.LabelFrame(left_col, text="1. Stock Firmware & XML Profile", padding=8)
        sec1.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        sec1.columnconfigure(1, weight=1)

        tk.Label(sec1, text="Firmware Folder:", bg="#f0f0f0", font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", padx=(0, 6), pady=2)
        ttk.Entry(sec1, state="readonly", textvariable=self.fw_folder_var, font=("Consolas", 9)).grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=2)
        ttk.Button(sec1, text="Browse...", command=self.browse_firmware_folder).grid(row=0, column=2, pady=2)

        tk.Label(sec1, text="Fastboot Binary:", bg="#f0f0f0", font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(0, 6), pady=2)
        ttk.Entry(sec1, state="readonly", textvariable=self.fastboot_bin_var, font=("Consolas", 9)).grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=2)
        ttk.Button(sec1, text="Browse...", command=self.browse_fastboot_binary).grid(row=1, column=2, pady=2)

        xml_row = tk.Frame(sec1, bg="#f0f0f0")
        xml_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        tk.Radiobutton(
            xml_row,
            text="flashfile.xml (Clean Install / Wipe)",
            variable=self.xml_profile_var,
            value="flashfile.xml",
            bg="#f0f0f0",
            font=("Segoe UI", 9, "bold"),
            command=self._reload_selected_xml_profile,
        ).pack(side="left", padx=(0, 12))
        tk.Radiobutton(
            xml_row,
            text="servicefile.xml (Keep Data)",
            variable=self.xml_profile_var,
            value="servicefile.xml",
            bg="#f0f0f0",
            font=("Segoe UI", 9),
            command=self._reload_selected_xml_profile,
        ).pack(side="left")
        ttk.Button(xml_row, text="Load Custom XML...", command=self.load_custom_xml_dialog).pack(side="right")

        # 2. Partition Execution Queue
        sec2 = ttk.LabelFrame(left_col, text="2. Partition Execution Queue", padding=8)
        sec2.grid(row=1, column=0, sticky="nsew")
        sec2.rowconfigure(1, weight=1)
        sec2.columnconfigure(0, weight=1)

        q_top = tk.Frame(sec2, bg="#f0f0f0")
        q_top.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Button(q_top, text="Select All", command=lambda: self._toggle_all_steps(True)).pack(side="left", padx=(0, 4))
        ttk.Button(q_top, text="Clear All", command=lambda: self._toggle_all_steps(False)).pack(side="left", padx=(0, 8))

        tk.Checkbutton(
            q_top,
            text="ARB Safe Skip (Legacy)",
            variable=self.arb_safe_var,
            bg="#f0f0f0",
            font=("Segoe UI", 9, "bold"),
            command=self._on_arb_toggle,
        ).pack(side="left")

        vb_box = ttk.Combobox(
            q_top,
            textvariable=self.vbmeta_mode_var,
            values=["normal", "skip", "disable_verity"],
            width=14,
            state="readonly",
            font=("Consolas", 9),
        )
        vb_box.pack(side="right")
        vb_box.bind("<<ComboboxSelected>>", lambda _e: self._manual_vbmeta())
        tk.Label(q_top, text="vbmeta:", bg="#f0f0f0", font=("Segoe UI", 9)).pack(side="right", padx=(0, 4))

        tree_frame = tk.Frame(sec2, bd=1, relief="sunken")
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        cols = ("run", "num", "op", "part", "file", "size", "verify", "status")
        self.queue_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        self.queue_tree.heading("run", text="Run")
        self.queue_tree.heading("num", text="#")
        self.queue_tree.heading("op", text="Operation")
        self.queue_tree.heading("part", text="Partition / Target")
        self.queue_tree.heading("file", text="Filename / Argument")
        self.queue_tree.heading("size", text="MiB")
        self.queue_tree.heading("verify", text="Integrity")
        self.queue_tree.heading("status", text="Action / Status")

        self.queue_tree.column("run", width=46, anchor="center", stretch=False)
        self.queue_tree.column("num", width=36, anchor="center", stretch=False)
        self.queue_tree.column("op", width=78, anchor="w", stretch=False)
        self.queue_tree.column("part", width=130, anchor="w")
        self.queue_tree.column("file", width=210, anchor="w")
        self.queue_tree.column("size", width=57, anchor="e", stretch=False)
        self.queue_tree.column("verify", width=105, anchor="w", stretch=False)
        self.queue_tree.column("status", width=150, anchor="w", stretch=False)

        self.queue_tree.tag_configure("ok", foreground="#107c10")
        self.queue_tree.tag_configure("skip", foreground="#b45309")
        self.queue_tree.tag_configure("err", foreground="#c50f1f")
        self.queue_tree.tag_configure("ready", foreground="#111111")
        self.queue_tree.bind("<ButtonRelease-1>", self._on_tree_click)
        self.queue_tree.bind("<Button-3>", self._queue_context)
        x_scroll = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.queue_tree.xview)
        self.queue_tree.configure(xscrollcommand=x_scroll.set)
        x_scroll.grid(row=1, column=0, sticky="ew")

        y_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.queue_tree.yview)
        self.queue_tree.configure(yscrollcommand=y_scroll.set)
        self.queue_tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")

        q_bot = tk.Frame(sec2, bg="#f0f0f0")
        q_bot.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        tk.Label(q_bot, textvariable=self.queue_summary_var, bg="#f0f0f0", fg="#555555", font=("Segoe UI", 8)).pack(side="left")

        filters = tk.Frame(sec2, bg="#f0f0f0")
        filters.grid(row=3, column=0, sticky="ew", pady=(4,0))
        ttk.Label(filters, text="Filter:").pack(side="left")
        ttk.Entry(filters, textvariable=self.queue_filter_var, width=16).pack(side="left", padx=4)
        self.queue_filter_var.trace_add("write", lambda *_: self._render_queue_tree())
        ttk.Button(filters, text="Export Plan", command=self.export_plan).pack(side="right")
        ttk.Button(filters, text="Verify MD5", command=self._start_background_md5).pack(side="right", padx=3)
        ttk.Label(q_bot, textvariable=self.checksum_summary_var).pack(side="right")
        # 3. Bootloader Unlock & Relock
        sec3 = ttk.LabelFrame(right_col, text="3. Bootloader Unlock & Relock", padding=8)
        sec3.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        sec3.columnconfigure(1, weight=1)

        r3_top = tk.Frame(sec3, bg="#f0f0f0")
        r3_top.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        ttk.Button(r3_top, text="Get Unlock Data", command=self.get_unlock_data).pack(side="left", padx=(0, 4))
        ttk.Button(r3_top, text="Copy String", command=self.copy_unlock_string).pack(side="left")
        ttk.Button(r3_top, text="Motorola Unlock Portal...", command=self.open_unlock_portal).pack(side="right")

        data_row = tk.Frame(sec3, bg="#f0f0f0")
        data_row.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0,4))
        self.unlock_data_entry = ttk.Entry(data_row, textvariable=self.unlock_display_var, state="readonly", show="*", font=("Consolas", 9))
        self.unlock_data_entry.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(data_row, text="Reveal", variable=self.unlock_reveal_var, command=lambda: self.unlock_data_entry.configure(show="" if self.unlock_reveal_var.get() else "*")).pack(side="right")
        tk.Label(sec3, text="Unlock Key:", bg="#f0f0f0", font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", padx=(0, 6), pady=2)
        ttk.Entry(sec3, textvariable=self.unlock_key_var, show="*", font=("Consolas", 9)).grid(row=2, column=1, sticky="ew", padx=(0, 6), pady=2)
        ttk.Button(sec3, text="Unlock Bootloader", command=self.unlock_bootloader).grid(row=2, column=2, pady=2)

        r3_bot = tk.Frame(sec3, bg="#f0f0f0")
        r3_bot.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        tk.Label(r3_bot, text="Relock Command:", bg="#f0f0f0", font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        ttk.Combobox(
            r3_bot,
            textvariable=self.relock_cmd_var,
            values=["oem lock", "flashing lock"],
            width=14,
            state="readonly",
            font=("Consolas", 9),
        ).pack(side="left")
        ttk.Button(r3_bot, text="Manual Lock...", command=self.safe_relock_bootloader).pack(side="right")
        ttk.Button(r3_bot, text="Verify Locked Boot (ADB)", command=self.verify_locked_boot).pack(side="right", padx=(0, 6))
        # ADB cannot execute Fastboot lock commands. This separate, explicit
        # user action offers a supported transition without automatic reboot.
        ttk.Button(sec3, text="Enter Fastboot (ADB)...", command=self.enter_fastboot_from_adb).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(5, 1))
        ttk.Label(sec3, textvariable=self.manual_lock_hint_var,
                  foreground="#775500", wraplength=460).grid(
            row=5, column=0, columnspan=3, sticky="ew", pady=(1, 3))

        # 4. Carrier Channel Configuration (ro.carrier)
        sec4 = ttk.LabelFrame(right_col, text="4. Carrier Channel Configuration (ro.carrier)", padding=8)
        sec4.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        c_row = tk.Frame(sec4, bg="#f0f0f0")
        c_row.pack(fill="x")
        ttk.Combobox(
            c_row,
            textvariable=self.carrier_select_var,
            values=COMMON_CARRIERS,
            width=12,
            font=("Consolas", 9),
        ).pack(side="left", padx=(0, 6))
        ttk.Button(c_row, text="Apply Carrier", command=self.apply_carrier_channel).pack(side="left", padx=(0, 4))
        ttk.Button(c_row, text="Erase Carrier", command=self.erase_carrier_channel).pack(side="left")

        tk.Label(c_row, textvariable=self.fw_patch_var, bg="#f0f0f0", fg="#005a9e", font=("Segoe UI", 8, "bold")).pack(side="right", padx=(8, 0))
        tk.Label(c_row, textvariable=self.fw_carrier_var, bg="#f0f0f0", fg="#5b21b6", font=("Segoe UI", 8, "bold")).pack(side="right")

        # 5. Flash Execution Controls
        sec5 = ttk.LabelFrame(right_col, text="5. Flash Execution Controls", padding=8)
        sec5.grid(row=2, column=0, sticky="ew", pady=(0, 6))

        f_opts = tk.Frame(sec5, bg="#f0f0f0")
        f_opts.pack(fill="x", pady=(0, 6))
        tk.Checkbutton(f_opts, text="Flash Dry-Run Only", variable=self.dry_run_var, bg="#f0f0f0", font=("Segoe UI", 9)).pack(side="left", padx=(0, 12))
        tk.Checkbutton(f_opts, text="Enforce MD5 (Live)", state="disabled", variable=self.enforce_md5_var, bg="#f0f0f0", font=("Segoe UI", 9)).pack(side="left")
        tk.Checkbutton(f_opts, text="Stop on Error (Live)", state="disabled", variable=self.stop_on_error_var, bg="#f0f0f0", font=("Segoe UI", 9)).pack(side="right")

        self.progress_bar = ttk.Progressbar(sec5, mode="determinate", maximum=100)
        self.progress_bar.pack(fill="x", pady=(0, 6))

        f_btns = tk.Frame(sec5, bg="#f0f0f0")
        f_btns.pack(fill="x")
        self.btn_start_flash = tk.Button(
            f_btns,
            text="Start Flash Sequence",
            bg="#0078d7",
            fg="#ffffff",
            activebackground="#005a9e",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            relief="raised",
            bd=1,
            pady=4,
            cursor="hand2",
            command=self.start_flash_sequence,
        )
        self.btn_start_flash.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_abort_flash = ttk.Button(f_btns, text="Abort", state="disabled", command=self.abort_flash_sequence)
        self.btn_abort_flash.pack(side="right")

        # 6. Output Console
        sec6 = ttk.LabelFrame(right_col, text="6. Output Console (Auto-saved in .\\Logs\\)", padding=8)
        sec6.grid(row=3, column=0, sticky="nsew")
        sec6.rowconfigure(1, weight=1)
        sec6.columnconfigure(0, weight=1)

        c_top = tk.Frame(sec6, bg="#f0f0f0")
        c_top.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Button(c_top, text="Open Logs Folder", command=self.open_logs_folder).pack(side="left", padx=(0, 4))
        ttk.Button(c_top, text="Save As...", command=self.save_log_as).pack(side="left")
        ttk.Button(c_top, text="Erase Modemst 1/2", command=self.erase_modemst_dialog).pack(side="right")
        ttk.Button(c_top, text="Clear", command=self.clear_console).pack(side="right", padx=(0, 4))

        con_frame = tk.Frame(sec6, bd=1, relief="sunken")
        con_frame.grid(row=1, column=0, sticky="nsew")
        con_frame.rowconfigure(0, weight=1)
        con_frame.columnconfigure(0, weight=1)

        self.console_text = tk.Text(
            con_frame,
            bg="#0c0c0c",
            fg="#e5e7eb",
            insertbackground="#ffffff",
            font=("Consolas", 9),
            wrap="word",
            state="disabled",
            height=10,
        )
        self.console_text.tag_configure("cmd", foreground="#38bdf8")
        self.console_text.tag_configure("success", foreground="#4ade80")
        self.console_text.tag_configure("warn", foreground="#facc15")
        self.console_text.tag_configure("error", foreground="#f87171")
        self.console_text.tag_configure("info", foreground="#9ca3af")
        self.console_text.tag_configure("stdout", foreground="#e5e7eb")

        con_scroll = ttk.Scrollbar(con_frame, orient="vertical", command=self.console_text.yview)
        self.console_text.configure(yscrollcommand=con_scroll.set)
        self.console_text.grid(row=0, column=0, sticky="nsew")
        con_scroll.grid(row=0, column=1, sticky="ns")

        # Bottom Status Bar
        status_bar = tk.Frame(self.root, bg="#f0f0f0", bd=1, relief="sunken", padx=10, pady=3)
        status_bar.pack(fill="x", side="bottom")
        tk.Label(status_bar, textvariable=self.status_bar_var, bg="#f0f0f0", fg="#111111", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(status_bar, textvariable=self.progress_pct_var, bg="#f0f0f0", fg="#005a9e", font=("Consolas", 9, "bold")).pack(side="right")

    def _make_telemetry_pair(self, parent: tk.Frame, title: str, initial: str, color: str, clickable: bool = False) -> tk.Label:
        tk.Label(parent, text=title, bg="#ffffff", fg="#555555", font=("Segoe UI", 9)).pack(side="left", padx=(0, 3))
        val_lbl = tk.Label(
            parent,
            text=initial,
            bg="#ffffff",
            fg=color,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2" if clickable else "",
        )
        val_lbl.pack(side="left", padx=(0, 14))
        if clickable:
            val_lbl.bind("<Button-1>", lambda _e: self.prompt_set_security_patch())
        return val_lbl

    def _update_prereq_badges(self) -> None:
        fb_ok = Path(self.fastboot_bin_var.get()).is_file() or bool(shutil.which(self.fastboot_bin_var.get()))
        adb_ok = Path(self.adb_path).is_file() or bool(shutil.which(self.adb_path))
        self.lbl_adb_status.config(text=f"ADB: {'OK' if adb_ok else 'MISSING'} / FB: {'OK' if fb_ok else 'MISSING'}", fg="#107c10" if fb_ok and adb_ok else "#c50f1f")

        drv_ok = False
        try:
            inf_dir = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "INF"
            if inf_dir.exists():
                for p in inf_dir.glob("oem*.inf"):
                    try:
                        txt = p.read_text(encoding="latin-1", errors="ignore").lower()
                        if "motorola" in txt or "22b8" in txt:
                            drv_ok = True
                            break
                    except OSError:
                        continue
        except Exception:
            pass
        self.lbl_driver_status.config(
            text="INSTALLED" if drv_ok else "NOT DETECTED",
            fg="#107c10" if drv_ok else "#b45309",
        )

    def _run_subprocess(self, args, log_output: bool = True, timeout: int = 20):
        cmd = [str(a) for a in args]
        display = cmd[:-1] + ["[REDACTED]"] if "unlock" in cmd and cmd[-1] != "unlock" else cmd
        if log_output:
            self._log(f"> {' '.join(display)}", "cmd")
        proc = None
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                    stdin=subprocess.DEVNULL, bufsize=1)
            lines = queue.Queue()
            def read_output():
                try:
                    for line in proc.stdout:
                        lines.put(line.rstrip())
                finally:
                    lines.put(None)
            reader = threading.Thread(target=read_output, daemon=True)
            reader.start()
            output = []
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                try:
                    line = lines.get(timeout=min(remaining, .2))
                except queue.Empty:
                    continue
                if line is None:
                    break
                output.append(line)
                if log_output:
                    self._log(line, "error" if "FAILED" in line else "stdout")
            rc = proc.wait(timeout=max(.1, deadline - time.monotonic()))
            combined = "\n".join(output)
            if rc == 0 and re.search(r"(?im)^\s*(?:FAILED\b|fastboot: error:)", combined):
                rc = 1
            return rc, combined
        except (OSError, subprocess.TimeoutExpired) as exc:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            msg = "Command timed out; device state may be incomplete." if isinstance(exc, subprocess.TimeoutExpired) else f"Command error: {exc}"
            if log_output:
                self._log(msg, "error")
            return -1, msg
        finally:
            if proc is not None and proc.stdout is not None:
                proc.stdout.close()

    def _request_close(self):
        if self.is_flashing or self.quick_busy:
            messagebox.showwarning("Operation in progress", "Wait for the current command to finish. Use Abort to stop between flash steps.", parent=self.root)
            return
        self._checksum_cancel.set()
        self.root.destroy()

    def _schedule_device_poll(self, delay=15000):
        if self._poll_after_id is not None:
            self.root.after_cancel(self._poll_after_id)
        self._poll_after_id = self.root.after(delay, self._poll_device_loop)

    def _poll_device_loop(self) -> None:
        self._poll_after_id = None
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            self._schedule_device_poll(2000)
            return
        self._refresh_device_worker(silent=True)

    def _finish_device_refresh(self):
        self.refresh_busy = False
        pending, self._pending_read = self._pending_read, None
        self._schedule_device_poll()
        if pending is not None:
            fb, serial, args, callback = pending
            current_fb = self.fastboot_bin_var.get().strip() or self.fastboot_path
            if (not self.is_flashing and not self.quick_busy and self.conn_mode == "FASTBOOT"
                    and self.device_serial == serial and current_fb == fb):
                self._run_quick_cmd(args, callback)
            else:
                self._log("Queued read canceled: Fastboot target changed or is unavailable.", "warn")

    def _refresh_device_worker(self, silent=False):
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            if not silent:
                self._log("Device refresh or another operation is already running.", "info")
            return
        if self._poll_after_id is not None:
            self.root.after_cancel(self._poll_after_id)
            self._poll_after_id = None
        self.refresh_busy = True
        fb = self.fastboot_bin_var.get().strip() or self.fastboot_path
        if not silent:
            self._log("Refreshing device information...", "info")
        def run():
            try:
                self._refresh_device_impl(fb, silent)
            except Exception as exc:
                self._log(f"Device detection failed: {exc}", "error")
                self.root.after(0, self._set_offline)
            finally:
                self.root.after(0, self._finish_device_refresh)
        threading.Thread(target=run, daemon=True).start()

    def _set_offline(self):
        # Display last known information during a requested reboot, never authorize commands.
        reconnect = getattr(self, "_reconnect", None)
        if reconnect and time.monotonic() < reconnect[1]:
            self.conn_mode = "RECONNECTING"
            self._refresh_device_labels()
            return
        self._reconnect = None
        self._clear_unlock_data()
        self.device_ril = {}
        self.conn_mode = "OFFLINE"
        self.device_serial = self.device_codename = self.device_slot = self.device_carrier = self.device_cid = "N/A"
        self.device_sec_patch = "Click to Set"
        self.device_patch_source = "unknown"
        self.device_bl_state = "UNKNOWN"
        self.last_logged_device_key = None
        self.detected_fastboot_path = None
        self.last_device_props = {}
        self._refresh_device_labels()

    def _probe_fastboot_connection(self, selected, silent=False):
        """Read-only Fastboot detection. Prefer the configured tool; try C:/adb if absent.

        Never accept an ambiguous device list, and never issue any write command.
        A fallback must be a real file and becomes the GUI's selected executable
        only after a single device was detected with that executable.
        """
        candidates = [selected]
        known = Path("C:/adb/fastboot.exe")
        if (known.is_file() and
                os.path.normcase(os.path.abspath(str(known))) !=
                os.path.normcase(os.path.abspath(selected))):
            candidates.append(str(known))

        for binary in candidates:
            rc, output = self._run_subprocess([binary, "devices"],
                                               log_output=not silent, timeout=6)
            serials = fastboot_serials(output) if rc == 0 else []
            if len(serials) > 1:
                self._log("Multiple Fastboot devices detected; refusing to select one.", "warn")
                return binary, None, True
            if len(serials) == 1:
                if binary != selected:
                    self._log("Selected Fastboot tool found no device. C:/adb/fastboot.exe detected one; "
                              "using this verified tool for the current session.", "warn")
                return binary, serials[0], False
            # Empty output with rc=0 is normal when the device is in
            # Android (ADB). Do not misleadingly call it a Fastboot error;
            # the caller checks ADB next and reports the actual mode.
            if rc != 0 and not silent:
                self._log(f"Fastboot devices query did not complete successfully "
                          f"with {binary} (exit {rc}); checking other available modes.", "warn")
        return selected, None, False

    def _probe_adb_connection(self, selected, silent=False):
        """Read-only ADB detection with a known Windows installation fallback.

        Never choose one device out of multiple connected/unauthorized targets.
        Retain unauthorized/offline status for actionable troubleshooting.
        """
        candidates = [selected]
        known = Path("C:/adb/adb.exe")
        if known.is_file() and os.path.normcase(os.path.abspath(str(known))) != os.path.normcase(os.path.abspath(selected)):
            candidates.append(str(known))
        problem = None
        for binary in candidates:
            rc, output = self._run_subprocess([binary, "devices"], log_output=not silent, timeout=10)
            if rc != 0:
                continue
            states = adb_device_states(output)
            if len(states) > 1:
                self._log("Multiple ADB devices/states detected; disconnect extras and retry.", "warn")
                return binary, None, True, states
            if len(states) == 1:
                if states[0][1] == "device":
                    if binary != selected:
                        self._log("Selected ADB executable found no authorized device; C:/adb/adb.exe detected one. Using that executable for this session.", "warn")
                    return binary, states[0][0], False, states
                problem = states
        return selected, None, False, problem or []


    def _refresh_device_impl(self, fb, silent: bool = False) -> None:
        adb = self.adb_path

        selected_fb = fb
        fb, fb_serial, ambiguous = self._probe_fastboot_connection(selected_fb, silent)
        if ambiguous:
            self.root.after(0, self._cancel_reconnect)
            return

        if fb_serial:
            all_rc, all_out = self._run_subprocess([fb, "-s", fb_serial, "getvar", "all"], log_output=not silent, timeout=8)
            props = normalized_props(all_out) if all_rc == 0 else {}

            # Query Motorola-specific hardware/build variables if standard getvar all omitted security_patch
            extra_lines = []
            ril = {}
            for extra_cmd in (
                ["getvar", "product"],
                ["getvar", "ro.build.version.security_patch"],
                ["getvar", "ro.build.fingerprint"],
                ["getvar", "ro.build.version.incremental"],
                ["oem", "hw"],
                ["oem", "read_sv"],
                ["getvar", "partition-size:super"],
            ):
                x_rc, x_out = self._run_subprocess([fb, "-s", fb_serial] + extra_cmd, log_output=False, timeout=5)
                if x_rc == 0 and x_out:
                    extra_lines.append(x_out)
                    if extra_cmd == ["oem", "read_sv"]:
                        ril = parse_ril(x_out)
                    if extra_cmd == ["getvar", "partition-size:super"]:
                        match = re.search(r"partition-size:super:\s*(0x[0-9a-fA-F]+)", x_out)
                        if match:
                            props["super-size"] = match[1]
                    for k, v in normalized_props(x_out).items():
                        if not props.get(k) or props[k].lower() in ("unknown", "none", "n/a"):
                            props[k] = v

            codename = props.get("product", "N/A")
            slot = props.get("current-slot", "N/A")
            if slot and slot != "N/A" and not slot.startswith("_"):
                slot = f"_{slot}"
            carrier = props.get("ro.carrier", "N/A")
            cid = props.get("cid", "N/A")

            bl_state = bootloader_state(props)

            combined_blob = f"{all_out}\n" + "\n".join(extra_lines)
            sec_patch = direct_patch(props)
            patch_source = "device" if sec_patch else "unknown"
            if not sec_patch:
                sec_patch = self.device_patch_cache.get(fb_serial, "")
                patch_source = "adb-cache" if sec_patch else "unknown"
            if not sec_patch:
                m_tag = re.search(r"(?:^|[^A-Za-z0-9])((?:A1[5-9]\d[A-Z]{2,4}|[A-Z]\d?[A-Z]{2,3}\d{2})\.\d+(?:-\d+)*)(?:[^A-Za-z0-9]|$)", combined_blob)
                if m_tag and (est := estimate_moto_build_date(m_tag.group(1))):
                    sec_patch = f"{est} (estimate: {m_tag.group(1)})"
                    patch_source = "estimate"
            sec_patch = sec_patch or "Click to Set"

            device_key = f"FASTBOOT:{fb_serial}:{codename}:{carrier}:{bl_state}"
            changed = device_key != self.last_logged_device_key
            self.last_logged_device_key = device_key

            def _apply_fb():
                self._device_arrived(fb_serial)
                if fb != selected_fb:
                    self.fastboot_bin_var.set(fb)
                    self._update_prereq_badges()
                self.detected_fastboot_path = fb
                self.last_device_props = props
                self.device_ril = ril
                if self._manual_patch and self._manual_patch[0] == fb_serial and patch_source in ("unknown", "estimate"):
                    shown_patch, shown_source = self._manual_patch[1], "manual"
                else:
                    shown_patch, shown_source = sec_patch, patch_source
                self.conn_mode = "FASTBOOT"
                self.device_serial = fb_serial
                self.device_codename = codename
                self.device_slot = slot
                self.device_carrier = carrier
                self.device_cid = cid
                self.device_sec_patch = shown_patch
                self.device_patch_source = shown_source
                self.device_bl_state = bl_state
                self._refresh_device_labels()
                if changed:
                    self._log(f"Detected Fastboot device: {fb_serial} ({codename})", "success")
                    cap = storage_capacity_gb(props.get("ufs"))
                    self._log(
                        f"UFS reported: {cap} GB" if cap else
                        "UFS capacity not reported; no storage-layout compatibility claim.",
                        "info" if cap else "warn",
                    )
                self._evaluate_auto_arb()

            self.root.after(0, _apply_fb)
            return

        # Check Android ADB independently of the Fastboot connection.
        adb, adb_serial, adb_ambiguous, adb_states = self._probe_adb_connection(adb, silent)
        if adb_ambiguous:
            self.root.after(0, self._set_offline)
            return
        if adb_serial:
            # Keep the verified binary for all subsequent targeted ADB commands.
            rc_adb, out_adb = self._run_subprocess([adb, "devices"], log_output=False, timeout=10)
            if rc_adb != 0 or adb_device_states(out_adb) != [(adb_serial, "device")]:
                self._log("ADB device changed during connection refresh; retry detection.", "warn")
                self.root.after(0, self._set_offline)
                return
            if not silent:
                self._log("Android (ADB) detected. No Fastboot device is expected while "
                          "Android is running; boot into bootloader Fastboot for Fastboot actions. "
                          "No command was sent to change device mode.", "info")
            receipt = self.restoration_receipts.get(adb_serial)
            _, prod = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.product.device"], log_output=False, timeout=5)
            _, car = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.carrier"], log_output=False, timeout=5)
            patch_rc, patch = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.build.version.security_patch"], log_output=False, timeout=5)
            _, slot = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.boot.slot_suffix"], log_output=False, timeout=5)
            _, flash_locked = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.boot.flash.locked"], log_output=False, timeout=5)

            direct = direct_patch({"security-patch": patch.strip()}) if patch_rc == 0 else ""
            patch_clean = direct or self.device_patch_cache.get(adb_serial, "Click to Set")
            if direct:
                self.device_patch_cache[adb_serial] = direct
                self._save_patch_cache()
            bl_state = "UNLOCKED" if flash_locked.strip() == "0" else ("LOCKED" if flash_locked.strip() == "1" else "UNKNOWN")

            # Observe a fully booted Global ROM even if an earlier app instance
            # performed the flash. Never infer a complete flash from ADB alone,
            # and never recover an incomplete live flash in this same session.
            if receipt is not None or adb_serial not in self.relock_session_blocks:
                brc, boot = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "sys.boot_completed"], log_output=False, timeout=5)
                frc, fingerprint = self._run_subprocess([adb, "-s", adb_serial, "shell", "getprop", "ro.build.fingerprint"], log_output=False, timeout=5)
                if receipt is None and brc == 0 and frc == 0:
                    try:
                        observed = fresh_global_adb_receipt(out_adb, adb_serial, boot, fingerprint,
                                                            car, flash_locked, slot)
                    except ValueError:
                        pass
                    else:
                        self.restoration_receipts[adb_serial] = observed
                        self._log("Global Android boot verified via fresh ADB (no same-session flash record). This is NOT proof of signed stock, both-slot integrity or safe relock.", "warn")
                elif receipt is not None:
                    authorized = [line.split()[0] for line in out_adb.splitlines()[1:]
                                  if len(line.split()) >= 2 and line.split()[1] == "device"]
                    global_profile = receipt.get("profile") == "avr_global"
                    variant, build, channel = ("avr_g", AVR_GLOBAL_BUILD, "teleu") if global_profile else ("avr_cn", AVR_CN_BUILD, "retcn")
                    boot_slot = slot.strip().lower().lstrip("_")
                    receipt["boot_verified"] = (authorized == [adb_serial] and brc == 0 and boot.strip() == "1"
                        and frc == 0 and avr_fingerprint_matches(fingerprint.strip(), variant, build)
                        and car.strip().casefold() == channel and bl_state == "UNLOCKED"
                        and (not global_profile or boot_slot in {"a", "b"}))
                    receipt["boot_slot"] = boot_slot if receipt["boot_verified"] else ""
                    if receipt["boot_verified"] and not receipt.get("boot_logged"):
                        receipt["boot_logged"] = True
                        self._log("Reference regional flash: Android boot and target carrier observed via ADB. Independent stock/rollback verification is still required before relock.", "info")

            device_key = f"ADB:{adb_serial}:{prod.strip()}"
            changed = device_key != self.last_logged_device_key
            self.last_logged_device_key = device_key

            def _apply_adb():
                self.adb_path = adb
                self._update_prereq_badges()
                self._device_arrived(adb_serial)
                self.detected_fastboot_path = None
                self.last_device_props = {}
                self.device_ril = {}
                self.conn_mode = "ADB"
                self.device_serial = adb_serial
                self.device_codename = prod.strip() or "N/A"
                self.device_slot = slot.strip() or "N/A"
                self.device_carrier = car.strip() or "N/A"
                self.device_cid = "N/A"
                self.device_sec_patch = patch_clean
                self.device_patch_source = "device" if direct else ("adb-cache" if parse_security_patch_tuple(patch_clean) else "unknown")
                self.device_bl_state = bl_state
                self._refresh_device_labels()
                if changed:
                    self._log(f"Connected ADB device: {adb_serial} ({self.device_codename})", "success")
                self._evaluate_auto_arb()

            self.root.after(0, _apply_adb)
            return

        if not silent:
            if adb_states and adb_states[0][1] == "unauthorized":
                self._log("ADB device is unauthorized: unlock the phone and accept the USB debugging authorization dialog, then Refresh Device.", "warn")
            elif adb_states and adb_states[0][1] == "offline":
                self._log("ADB device is offline: reconnect USB and refresh authorization, then Refresh Device.", "warn")
            elif adb_states:
                self._log(f"ADB device is in {adb_states[0][1]} mode, not normal authorized Android ADB.", "warn")
            else:
                self._log("No single Fastboot device and no authorized Android ADB device detected. "
                          "Check phone mode, USB authorization, selected tools and cable.", "warn")
        self.root.after(0, self._set_offline)

    def _refresh_device_labels(self) -> None:
        hint = getattr(self, "manual_lock_hint_var", None)
        if hint is not None:
            hint.set(fastboot_mode_hint(self.conn_mode, self.device_bl_state))
        conn_color = "#0078d7" if self.conn_mode == "FASTBOOT" else ("#107c10" if self.conn_mode == "ADB" else "#c50f1f")
        self.lbl_conn.config(text=self.conn_mode, fg=conn_color)
        self.lbl_serial.config(text=self.device_serial)
        self.lbl_codename.config(text=self.device_codename)
        self.lbl_slot.config(text=self.device_slot)
        self.lbl_carrier.config(text=self.device_carrier)
        self.lbl_cid.config(text=self.device_cid)
        self.lbl_sec_patch.config(text=self.device_sec_patch)
        props = self.last_device_props
        capacity = storage_capacity_gb(props.get("ufs"))
        self.lbl_storage.config(text=f"{capacity} GB" if capacity else "Unknown")
        fp = props.get("ro.build.fingerprint", "").split("/")
        self.lbl_model.config(text=props.get("sku", "N/A"))
        self.lbl_variant.config(text=fp[1] if len(fp)>1 else "N/A")
        self.lbl_android.config(text=fp[2].split(":",1)[-1] if len(fp)>2 else "N/A")
        self.lbl_ril.config(text=" / ".join(str(self.device_ril.get(i,"?")) for i in (0,2)))
        try:
            super_label = f"{int(props.get('super-size',''),16)/2**30:g} GiB"
        except ValueError:
            super_label = "Unknown"
        self.lbl_super.config(text=super_label)
        mv = props.get("battery-voltage", "")
        self.lbl_battery.config(text=mv+" mV" if mv.isdecimal() else "Unknown", fg="#b45309" if mv.isdecimal() and int(mv)<3600 else "#111111")
        bl_color = "#107c10" if self.device_bl_state == "UNLOCKED" else "#c50f1f" if self.device_bl_state == "LOCKED" else "#b45309"
        self.lbl_bl.config(text=self.device_bl_state, fg=bl_color)

    def prompt_set_security_patch(self) -> None:
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            return
        props = getattr(self, "last_device_props", {})
        bl_hint = props.get("version-bootloader", "")
        fp_hint = props.get("ro.build.fingerprint", "")
        hint_lines = []
        if bl_hint:
            hint_lines.append(f"Bootloader: {bl_hint}")
        if fp_hint:
            hint_lines.append(f"Fingerprint: {fp_hint}")
        hint_block = (
            "\n\nNote: Fastboot mode does not expose Android's security_patch string directly unless cached from ADB.\n"
            + "\n".join(hint_lines)
            if hint_lines
            else "\n\nTip: Connect in Android (ADB) once to auto-read & cache it, or type your date / Moto Build Tag."
        )

        val = simpledialog.askstring(
            "Device Security Patch",
            "Enter current device Security Patch date (YYYY-MM-DD) or Moto Build Tag (e.g. W3WW36.65-64-4):" + hint_block,
            initialvalue="" if self.device_sec_patch in ("N/A", "Click to Set") else self.device_sec_patch,
            parent=self.root,
        )
        if val and val.strip():
            cleaned = val.strip()
            est = estimate_moto_build_date(cleaned)
            if est and not parse_security_patch_tuple(cleaned):
                cleaned = f"{est} ({cleaned})"
            if not parse_security_patch_tuple(cleaned):
                messagebox.showerror("Invalid date", "Enter a valid date or recognized build tag.", parent=self.root)
                return
            self.device_sec_patch = cleaned + " (manual)"
            self.device_patch_source = "manual"
            self._manual_patch = (self.device_serial, self.device_sec_patch)
            self._refresh_device_labels()
            self._log(f"Device security patch set to: {cleaned}", "info")
            self._evaluate_auto_arb()

    def browse_fastboot_binary(self) -> None:
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            return
        chosen = filedialog.askopenfilename(
            title="Select fastboot.exe",
            filetypes=[("Executable", "*.exe"), ("All Files", "*.*")],
        )
        if chosen:
            self.fastboot_bin_var.set(chosen)
            self._set_offline()
            self._update_prereq_badges()
            self._refresh_device_worker()

    def browse_firmware_folder(self) -> None:
        if self.is_flashing or self.quick_busy:
            return
        folder = filedialog.askdirectory(title="Select Extracted Motorola Stock Firmware Folder")
        if not folder:
            return
        self.fw_folder_var.set(folder)
        self._reload_selected_xml_profile()

    def _reload_selected_xml_profile(self) -> None:
        if self.is_flashing or self.quick_busy:
            return
        folder_str = self.fw_folder_var.get().strip()
        if not folder_str:
            return
        folder = Path(folder_str)
        target_xml = folder / self.xml_profile_var.get()
        if not target_xml.is_file():
            self._cancel_checksums()
            self.loaded_xml = None
            self.steps = []
            self.raw_steps = []
            self.fw_model = ""
            self.fw_patch_source = "unknown"
            self.fw_patch_var.set("FW Patch: Unknown")
            self._render_queue_tree()
            self._log(f"Selected profile {target_xml.name} is missing; no fallback to a wipe profile.", "error")
            return
        self.load_xml_file(target_xml)

    def load_custom_xml_dialog(self) -> None:
        if self.is_flashing or self.quick_busy:
            return
        chosen = filedialog.askopenfilename(
            title="Select Motorola flashfile.xml / servicefile.xml",
            filetypes=[("XML Files", "*.xml"), ("All Files", "*.*")],
        )
        if chosen:
            p = Path(chosen)
            self.fw_folder_var.set(str(p.parent))
            self.load_xml_file(p)

    def _detect_firmware_security_patch(self, fw_dir: Path, raw_xml_text: str) -> str:
        self.fw_patch_source = "unknown"
        root = ET.fromstring(raw_xml_text)
        values = []
        for elem in root.iter():
            if elem.tag.lower() in ("security_patch", "security-patch", "securitypatch", "ro.build.version.security_patch"):
                values.append(elem.text or elem.get("value", "") or elem.get("date", ""))
            for key, value in elem.attrib.items():
                if key.lower() in ("security_patch", "security-patch", "securitypatch", "ro.build.version.security_patch"):
                    values.append(value)
        dates = {v.strip() for v in values if direct_patch({"security-patch": v.strip()})}
        avb_dates = set()
        for name in ("vbmeta.img", "vbmeta_system.img"):
            # Only use files named in this manifest, not unrelated files in the folder.
            if any(e.get("operation", "").lower() == "flash" and e.get("filename") == name for e in root.findall(".//step")):
                try:
                    avb_dates.update(avb_system_patches(safe_image_path(fw_dir, name)))
                except ValueError:
                    pass
        combined = dates | avb_dates
        if len(combined) > 1:
            return "Unknown (conflicting firmware patch metadata)"
        if len(combined) == 1:
            self.fw_patch_source = "explicit XML" if dates else "AVB system property"
            return combined.pop()
        for name in ("boot.img", "init_boot.img", "recovery.img"):
            if decoded := decode_android_boot_image_patch(fw_dir / name):
                self.fw_patch_source = "boot month"
                return f"{decoded} (boot month hint)"
        for source in (fw_dir.name, raw_xml_text[:3000]):
            m = re.search(r"(?:^|[^A-Za-z0-9])((?:A1[5-9]\d[A-Z]{2,4}|[A-Z]\d?[A-Z]{2,3}\d{2})\.\d+(?:-\d+)*)(?:[^A-Za-z0-9]|$)", source)
            if m and (est := estimate_moto_build_date(m[1])):
                self.fw_patch_source = "estimate"
                return f"{est} (estimate: {m[1]})"
        return "Unknown"

    def load_xml_file(self, xml_path: Path) -> None:
        if self.is_flashing or self.quick_busy:
            return
        self._cancel_checksums()
        self._manual_profile = False
        self.loaded_xml = None
        self._auto_arb_key = None
        self.steps = []
        self.raw_steps = []
        self.fw_model = ""
        self.fw_patch_source = "unknown"
        self.fw_patch_var.set("FW Patch: Unknown")
        self._render_queue_tree()
        try:
            if xml_path.stat().st_size > 2 * 1024 * 1024:
                raise ValueError("XML manifest exceeds 2 MiB")
            raw_text = xml_path.read_text(encoding="utf-8-sig")
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", raw_text, re.I):
                raise ValueError("DTD/entity declarations are not supported")
            tree = ET.fromstring(raw_text)
        except Exception as exc:
            self._log(f"Failed to parse XML {xml_path.name}: {exc}", "error")
            return

        fw_dir = xml_path.parent.resolve()
        self.loaded_xml = xml_path.resolve()
        if xml_path.name.lower() in ("flashfile.xml", "servicefile.xml"):
            self.xml_profile_var.set(xml_path.name.lower())
        self.loaded_xml_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        models = {e.get("model", "").strip() for e in tree.findall(".//phone_model")} - {""}
        self.fw_model = next(iter(models)) if len(models) == 1 else ""
        self.fw_folder_var.set(str(fw_dir))
        self._log(f"Manifest product: {self.fw_model or 'Unknown'}", "info")
        # Auto-detect firmware carrier from folder/XML (underscore-safe so _TELEU_ matches)
        detected_car = {AVR_CN_MANIFEST: "retcn", AVR_GLOBAL_MANIFEST: "teleu"}.get(self.loaded_xml_hash) or infer_carrier(fw_dir, raw_text)
        self.fw_carrier_var.set(f"FW Carrier: {detected_car or 'Unknown'}")
        self.carrier_select_var.set(detected_car)
        if detected_car:
            self._log(f"Firmware carrier candidate: {detected_car} (manifest/folder hint)", "info")
        else:
            self._log("Firmware carrier unknown or ambiguous; no default selected.", "warn")

        fw_patch = self._detect_firmware_security_patch(fw_dir, raw_text)
        self.fw_patch_var.set(f"FW Patch: {fw_patch}")

        parsed = []
        for idx, elem in enumerate(tree.findall(".//step"), start=1):
            op = (elem.attrib.get("operation") or "").strip().lower()
            part = (elem.attrib.get("partition") or "").strip()
            fname = (elem.attrib.get("filename") or "").strip()
            var = (elem.attrib.get("var") or "").strip()
            md5_expected = (elem.attrib.get("MD5") or elem.attrib.get("md5") or "").strip().lower()
            parsed.append(
                {
                    "num": idx,
                    "operation": op,
                    "partition": part,
                    "filename": fname,
                    "var": var,
                    "md5": md5_expected,
                    "enabled": True,
                    "selected": True,
                    "status": "Ready",
                }
            )

        self.raw_steps = parsed
        self.steps = [dict(s) for s in parsed]
        self._evaluate_auto_arb()
        self._recompute_step_states()
        self._log(f"Loaded {len(self.steps)} steps from {xml_path.name}.", "success")
        self._start_background_md5()

    def _evaluate_auto_arb(self) -> None:
        if self.is_flashing or not self.steps or getattr(self,"_manual_profile",False) or self.device_serial in ("", "N/A"):
            return
        fw_patch = self.fw_patch_var.get().replace("FW Patch:", "").strip()
        d, f = parse_security_patch_tuple(self.device_sec_patch), parse_security_patch_tuple(fw_patch)
        fw_carrier = self.fw_carrier_var.get().split(":",1)[-1].strip().lower() if hasattr(self,"fw_carrier_var") else "unknown"
        device_carrier = getattr(self,"device_carrier", "N/A").lower()
        cross = fw_carrier not in ("", "unknown") and device_carrier not in ("", "n/a", "unknown") and fw_carrier != device_carrier
        key = (self.loaded_xml, self.device_serial, d, f, cross)
        if getattr(self, "_auto_arb_key", None) == key:
            return  # Do not overwrite manual choices on every polling cycle.
        self._auto_arb_key = key
        if d and f and f < d:
            self.arb_safe_var.set(True)
            self.vbmeta_mode_var.set("disable_verity")
            self._log("Older patch indicated: legacy GPT/BL skip and modified vbmeta selected. Experimental only; not anti-brick protection.", "warn")
        elif cross:
            self.arb_safe_var.set(True)
            self.vbmeta_mode_var.set("normal")
            self._log("Cross-region firmware detected: legacy skip selected for review only; compatibility unverified.", "warn")
        elif d and f:
            self.arb_safe_var.set(False)
            self.vbmeta_mode_var.set("normal")
        else:
            self.arb_safe_var.set(True)
            self.vbmeta_mode_var.set("normal")
            self._log("Patch unknown: legacy skip selected for review; no automatic verification change.", "warn")
        self._recompute_step_states()

    def _on_arb_toggle(self) -> None:
        if self.is_flashing:
            return
        self._manual_profile = True
        if not self.arb_safe_var.get():
            self.vbmeta_mode_var.set("normal")
        self._recompute_step_states()
        self._log("Legacy Safe Skip enabled: experimental partial flash; no compatibility guarantee." if self.arb_safe_var.get() else "Legacy Safe Skip disabled: critical images are no longer excluded by this mode.", "warn")

    def _recompute_step_states(self) -> None:
        if self.is_flashing:
            return
        folder = self.loaded_xml.parent if self.loaded_xml else Path(self.fw_folder_var.get() or ".")
        service = self.loaded_xml is not None and "servicefile" in self.loaded_xml.name.lower()
        vb = self.vbmeta_mode_var.get()
        legacy = self.arb_safe_var.get()
        for step in self.steps:
            part = step["partition"].lower()
            reason = legacy_skip_reason(step, vb, service) if legacy else ""
            if not reason and service and step["operation"] == "erase" and part in DATA_ERASE:
                reason = "Skipped (Keep Data)"
            if not reason and is_vbmeta_step(step) and vb == "skip":
                reason = "Skipped (vbmeta)"
            if not reason:
                try:
                    step_args(step, folder, vb)
                except ValueError as exc:
                    reason = str(exc)
            step["blocked"] = bool(reason)
            step["enabled"] = not reason and step.get("selected", True)
            status = reason or ("Skipped (manual)" if not step["enabled"] else "Ready")
            if step["enabled"] and ((step["operation"] == "erase" and part in STOCK_CONFIG_ERASE) or (step["operation"] == "oem" and step["var"] in STOCK_CONFIG_OEM)):
                status = "Ready (stock cleanup)"
            if step["enabled"] and is_vbmeta_step(step) and vb == "disable_verity":
                status += " (modified vbmeta)"
            step["status"] = status
        self._render_queue_tree()

    def _render_queue_tree(self) -> None:
        view = self.queue_tree.yview()
        xview = self.queue_tree.xview()
        selection = self.queue_tree.selection()
        for item in self.queue_tree.get_children():
            self.queue_tree.delete(item)

        enabled_count = 0
        for idx, s in enumerate(self.steps):
            if s["enabled"]:
                enabled_count += 1
            marker = "[X]" if s["enabled"] else "[ ]"
            target = s["partition"] if s["partition"] else "-"
            arg = s["filename"] if s["filename"] else (s["var"] if s["var"] else "-")
            query = self.queue_filter_var.get().strip().casefold()
            if query and query not in f"{target} {arg} {s['operation']}".casefold():
                continue
            st = s["status"]
            integrity, size = self._checksum_results.get(idx, ("Pending" if s["operation"] == "flash" else "—", None))
            tag = "ok" if ("OK" in st or st == "OKAY") else ("skip" if "Skip" in st else ("err" if ("Missing" in st or "FAIL" in st) else "ready"))
            if "FAILED" in integrity or "INVALID" in integrity or "Missing" in integrity:
                tag = "err"
            elif integrity == "MD5 OK" and tag == "ready":
                tag = "ok"
            self.queue_tree.insert("", "end", iid=str(idx), values=(marker, s["num"], s["operation"], target, arg, f"{size/2**20:.1f}" if size is not None else "—", integrity, st), tags=(tag,))
        self.queue_tree.selection_set([i for i in selection if self.queue_tree.exists(i)])
        if view: self.queue_tree.yview_moveto(view[0])
        if xview: self.queue_tree.xview_moveto(xview[0])

        self.queue_summary_var.set(f"{enabled_count} of {len(self.steps)} steps enabled")

    def _on_tree_click(self, event) -> None:
        if self.is_flashing:
            return
        row_id = self.queue_tree.identify_row(event.y)
        if row_id and self.queue_tree.identify_column(event.x) == "#1":
            step = self.steps[int(row_id)]
            if not step.get("blocked"):
                step["selected"] = not step["enabled"]
                self._recompute_step_states()

    def _toggle_all_steps(self, enable: bool) -> None:
        if self.is_flashing:
            return
        for step in self.steps:
            step["selected"] = enable
        self._recompute_step_states()

    def _manual_vbmeta(self):
        self._manual_profile = True
        self._recompute_step_states()

    def _clear_unlock_data(self):
        self.unlock_data_clean = ""
        self.unlock_display_var.set("")
        self.unlock_key_var.set("")
        self.unlock_reveal_var.set(False)
        self.unlock_data_entry.configure(show="*")

    def _device_arrived(self, serial):
        if serial != self.device_serial:
            self._clear_unlock_data()
            self._manual_patch = None
            self._manual_profile = False
        self._reconnect = None

    def _cancel_reconnect(self):
        self._reconnect = None
        self._set_offline()

    def _cancel_checksums(self):
        self._checksum_cancel.set()
        self._checksum_generation += 1
        self._checksum_results = {}
        self._checksum_busy = False
        self.checksum_summary_var.set("MD5: no firmware")

    def _start_background_md5(self):
        if self.is_flashing or not self.loaded_xml:
            return
        self._cancel_checksums()
        token = self._checksum_generation
        cancel = self._checksum_cancel = threading.Event()
        folder = self.loaded_xml.parent
        jobs = [(i, s["filename"], s["md5"]) for i,s in enumerate(self.steps) if s["operation"] == "flash"]
        self._checksum_busy = bool(jobs)
        self.checksum_summary_var.set(f"MD5: 0/{len(jobs)} checked")
        self._render_queue_tree()
        def update(i, status, size):
            if token != self._checksum_generation or cancel.is_set(): return
            self._checksum_results[i] = (status,size)
            done = len(self._checksum_results)
            ok = sum(v[0] == "MD5 OK" for v in self._checksum_results.values())
            self.checksum_summary_var.set(f"MD5: {ok}/{len(jobs)} OK ({done} checked)")
            self._render_queue_tree()
            if done == len(jobs):
                self._checksum_busy = False
                self._log(f"Background MD5: {ok}/{len(jobs)} image steps passed. Preview only; live flash rechecks files.", "success" if ok == len(jobs) else "warn")
        def work():
            cache = {}
            for i,name,expected in jobs:
                if cancel.is_set(): return
                try:
                    path = safe_image_path(folder,name)
                    key = (path, expected)
                    if key not in cache:
                        before = path.stat()
                        status = image_checksum(path,expected,cancel)
                        after = path.stat()
                        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns): status="MD5 FAILED (changed)"
                        cache[key] = (status,after.st_size)
                    status,size = cache[key]
                except (ValueError,OSError):
                    status,size = "Missing/unsafe file",None
                if cancel.is_set(): return
                try: self.root.after(0, lambda i=i,status=status,size=size: update(i,status,size))
                except (RuntimeError,tk.TclError): return
        threading.Thread(target=work,daemon=True).start()

    def _queue_context(self,event):
        row = self.queue_tree.identify_row(event.y)
        if not row: return
        self.queue_tree.selection_set(row)
        menu = tk.Menu(self.root,tearoff=False)
        def toggle():
            if not self.is_flashing and not self.steps[int(row)].get("blocked"):
                self.steps[int(row)]["selected"] = not self.steps[int(row)]["enabled"]
                self._recompute_step_states()
        menu.add_command(label="Toggle selected step",command=toggle)
        menu.add_command(label="Export full plan",command=self.export_plan)
        menu.tk_popup(event.x_root,event.y_root)

    def export_plan(self):
        if not self.loaded_xml: return
        dest = filedialog.asksaveasfilename(title="Export preview plan (not executable)",defaultextension=".txt",filetypes=[("Text files","*.txt")])
        if not dest: return
        rows = ["MotoFlasher preview only - not a validated flash script", f"Manifest: {self.loaded_xml.name}", f"Variant: {self.fw_model}; vbmeta: {self.vbmeta_mode_var.get()}", "# | enabled | operation | partition | image | integrity | status"]
        for i,step in enumerate(self.steps):
            rows.append(" | ".join(str(x) for x in (step["num"], step["enabled"],step["operation"],step["partition"],step["filename"],self._checksum_results.get(i,("Unknown",None))[0],step["status"])))
        try: Path(dest).write_text("\n".join(rows)+"\n",encoding="utf-8")
        except OSError as exc: self._log(f"Plan export failed: {exc}","error")

    def _quick_target(self):
        if self.is_flashing or self.quick_busy:
            messagebox.showwarning("Operation in progress", "Another device operation is running. Wait for it to finish.", parent=self.root)
            return None
        if self.refresh_busy:
            self._log("Read-only device refresh in progress. No bootloader command sent.", "info")
            return None
        fb = self.fastboot_bin_var.get().strip() or self.fastboot_path
        if self.conn_mode == "ADB":
            # Android ADB is a valid connection, not a failed Fastboot scan.
            # No repeat refresh, modal popup, command or automatic reboot.
            self._log("Android (ADB) mode is active. Use Enter Fastboot (ADB) to request "
                      "an explicit reboot to bootloader, or use Refresh Device after switching modes. "
                      "Manual Fastboot action not sent.", "info")
            return None
        if self.conn_mode != "FASTBOOT" or self.device_serial in ("", "N/A"):
            # A cached OFFLINE state can be stale. Refresh once (nonmodally);
            # do not queue the requested lock/flash/unlock action.
            self._refresh_device_worker(silent=False)
            self._log("No cached Fastboot connection. Read-only refresh requested; "
                      "check the device strip before retrying. No bootloader command sent.", "info")
            return None
        detected = getattr(self, "detected_fastboot_path", None)
        if (isinstance(detected, str) and detected and
                os.path.normcase(os.path.abspath(detected)) !=
                os.path.normcase(os.path.abspath(fb))):
            self._refresh_device_worker(silent=False)
            self._log("Fastboot executable changed; read-only refresh requested. "
                      "No bootloader command sent.", "info")
            return None
        return (fb, self.device_serial)

    def reboot_to_bootloader(self):
        """Mode-aware toolbar/menu action; no commands queued across modes.

        Android -> ask for a uniquely targeted ADB reboot to bootloader.
        Fastboot -> issue an explicitly requested, targeted Fastboot reboot.
        Offline / mode-transition -> read-only recheck only.
        """
        if self.conn_mode == "ADB":
            self.enter_fastboot_from_adb()
        elif self.conn_mode == "FASTBOOT":
            self._run_quick_cmd(["reboot-bootloader"])
        else:
            self._quick_target()

    def enter_fastboot_from_adb(self):
        """Explicit user-confirmed ADB reboot to bootloader; never auto-lock."""
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            self._log("Cannot request bootloader reboot during another device operation.", "info")
            return
        if self.conn_mode != "ADB" or self.device_serial in ("", "N/A"):
            self._log("Enter Fastboot (ADB) requires one authorized Android ADB device. "
                      "Otherwise use Refresh Device and verify your current connection.", "info")
            return
        adb, serial = self.adb_path, self.device_serial
        if not messagebox.askyesno(
            "Enter bootloader Fastboot",
            "Reboot this Android ADB device into bootloader Fastboot mode?\n\n"
            "This will interrupt the running Android session. It will NOT unlock, lock, "
            "flash, erase or modify firmware. Continue only with the phone connected "
            "and exactly one authorized Android device.",
            parent=self.root
        ):
            return
        self.quick_busy = True

        def worker():
            try:
                rc, output = self._run_subprocess([adb, "devices"], log_output=False, timeout=6)
                states = [(parts[0], parts[1]) for line in output.splitlines()[1:]
                          if len(parts := line.split()) >= 2 and
                          parts[1] in ("device", "unauthorized", "offline", "recovery", "sideload")]
                if rc != 0 or states != [(serial, "device")]:
                    raise ValueError("Android ADB target changed or is not uniquely authorized; reboot canceled.")
                rc, _ = self._run_subprocess([adb, "-s", serial, "reboot", "bootloader"],
                                             log_output=True, timeout=30)
                if rc != 0:
                    raise RuntimeError("ADB reboot to bootloader failed; inspect the device state.")
                self._log("ADB reboot to bootloader requested. Refresh Device once Fastboot appears. "
                          "No lock or firmware write issued.", "info")
                self.root.after(0, self._set_offline)
            except Exception as exc:
                self._log(f"Enter Fastboot (ADB) canceled: {exc}", "warn")
            finally:
                self.root.after(0, self._finish_quick_command)

        threading.Thread(target=worker, daemon=True).start()

    def _target_present(self, fb, serial):
        rc, out = self._run_subprocess([fb, "devices"], log_output=False, timeout=5)
        return rc == 0 and fastboot_serials(out) == [serial]

    def _run_quick_cmd(self, fb_args, on_result=None) -> None:
        # Only explicitly read-only commands may wait for a running refresh.
        # Never defer a write, reboot, unlock, or erase behind the user's back.
        if (self.refresh_busy and not self.is_flashing and not self.quick_busy
                and tuple(fb_args) in {("getvar", "all"), ("oem", "hw"), ("oem", "get_unlock_data"), ("oem", "read_sv")}
                and self.conn_mode == "FASTBOOT" and self.device_serial not in ("", "N/A")):
            if self._pending_read is None:
                fb = self.fastboot_bin_var.get().strip() or self.fastboot_path
                self._pending_read = (fb, self.device_serial, list(fb_args), on_result)
                self._log("Read request queued; waiting for device refresh to finish.", "info")
            else:
                self._log("A read request is already queued. Wait for it to finish.", "info")
            return
        target = self._quick_target()
        if not target:
            return
        fb, serial = target
        receipt = self.restoration_receipts.get(serial)
        if receipt is not None:
            target_channel = "teleu" if receipt.get("profile") == "avr_global" else "retcn"
            permitted = (["getvar", "all"], ["oem", "hw"], ["oem", "read_sv"], ["oem", "get_unlock_data"],
                         ["reboot"], ["reboot-bootloader"], ["reboot", "bootloader"], ["reboot", "fastboot"],
                         ["oem", "config", "carrier", target_channel])
            if fb_args not in permitted:
                self.restoration_receipts.pop(serial, None)
                self._log("Restoration receipt invalidated by another device operation.", "warn")
            elif fb_args == ["oem", "config", "carrier", target_channel]:
                receipt["boot_verified"] = False
                receipt["boot_logged"] = False
        self.quick_busy = True
        reboot = fb_args in (["reboot-bootloader"], ["reboot", "fastboot"], ["reboot", "bootloader"], ["reboot"])
        if reboot:
            self._reconnect = (serial, time.monotonic() + 45)
            self.conn_mode = "RECONNECTING"
            self._refresh_device_labels()
        def worker():
            try:
                if not self._target_present(fb, serial):
                    self._log("Fastboot target changed or multiple devices detected. Command canceled.", "error")
                    return
                sensitive = fb_args[:2] in (["oem", "get_unlock_data"], ["oem", "unlock"])
                rc, out = self._run_subprocess([fb, "-s", serial] + list(fb_args), log_output=not sensitive, timeout=30)
                if sensitive:
                    self._log(f"Bootloader command returned {rc}; sensitive output withheld.", "info" if rc == 0 else "error")
                if reboot and rc != 0:
                    self.root.after(0, self._cancel_reconnect)
                if on_result:
                    self.root.after(0, lambda: on_result(rc, out))
            finally:
                self.root.after(0, self._finish_quick_command)
        threading.Thread(target=worker, daemon=True).start()

    def _finish_quick_command(self):
        self.quick_busy = False
        self._schedule_device_poll(1000)

    def get_unlock_data(self) -> None:
        self._clear_unlock_data()
        def result(rc, out):
            if rc == 0:
                chunks = re.findall(r"(?m)^\(bootloader\)\s*([0-9A-Fa-f#]+)\s*$", out)
                self.unlock_data_clean = "".join(chunks)
                self.unlock_display_var.set(self.unlock_data_clean)
                self._log("Unlock data ready to copy." if chunks else "Could not parse unlock data.", "info")
        self._run_quick_cmd(["oem", "get_unlock_data"], result)

    def copy_unlock_string(self) -> None:
        if not self.unlock_data_clean:
            messagebox.showinfo("No Unlock Data", "Click 'Get Unlock Data' in Fastboot mode first.", parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.unlock_data_clean)
        self._log("Copied 1-line bootloader unlock string to clipboard.", "info")

    def open_unlock_portal(self) -> None:
        webbrowser.open("https://en-us.support.motorola.com/app/standalone/bootloader/unlock-your-device-a")

    def unlock_bootloader(self) -> None:
        key = self.unlock_key_var.get().strip()
        if not re.fullmatch(r"[A-Za-z0-9]{20}", key):
            messagebox.showwarning("Unlock Key Required", "Paste your 20-character Motorola Unlock Key first.", parent=self.root)
            return
        if not messagebox.askyesno(
            "Confirm Bootloader Unlock",
            "Unlocking the bootloader will WIPE ALL USER DATA on the phone.\n\n"
            "After sending the command, use the Volume keys on your phone to select 'UNLOCK THE BOOTLOADER' and press Power.\n\nProceed?",
            parent=self.root,
        ):
            return
        self._run_quick_cmd(["oem", "unlock", key])

    def safe_relock_bootloader(self) -> None:
        # Flash Dry-Run is intentionally independent of the explicit Manual
        # Lock command. Never silently execute: the user must separately type
        # LOCK BOOTLOADER after the app checks the selected Fastboot device.
        target = self._quick_target()
        if not target:
            return
        fb, serial = target
        command = self.relock_cmd_var.get()
        self.quick_busy = True

        def fresh():
            if not self._target_present(fb, serial):
                raise ValueError("Exactly one original Fastboot target must remain connected.")
            rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "all"], log_output=False, timeout=8)
            if rc != 0:
                raise ValueError("Unable to read fresh bootloader information for MediaTek exclusion.")
            props = normalized_props(out)
            rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "is-userspace"], log_output=False, timeout=5)
            if rc != 0:
                raise ValueError("Unable to establish bootloader Fastboot mode.")
            props["is-userspace"] = normalized_props(out).get("is-userspace", "")
            rc, out = self._run_subprocess([fb, "-s", serial, "oem", "hw"], log_output=False, timeout=5)
            if rc == 0:
                for key, value in normalized_props(out).items():
                    if not props.get(key) or props[key].casefold() in ("unknown", "n/a", "none"):
                        props[key] = value
            args = manual_lock_action(props, command)
            return props, args

        def fail(exc):
            self._log(f"Manual bootloader lock not sent or uncertain: {exc}", "error")
            title = "Bootloader already locked" if "already reports locked" in str(exc) else "Manual lock not completed"
            if title == "Bootloader already locked":
                messagebox.showinfo(title, "The selected phone already reports LOCKED. No second lock command is necessary or sent.", parent=self.root)
            else:
                messagebox.showwarning(title, str(exc), parent=self.root)

        def confirm(props, args):
            unknown_processor_warning = (
                "PROCESSOR NOT IDENTIFIED: the bootloader did not report a recognizable processor. "
                "This could still be MediaTek. Verify the chipset independently before proceeding.\n\n"
                if manual_lock_chipset(props) == "unidentified" else ""
            )
            warning = (
                "MANUAL BOOTLOADER LOCK — PERMANENT BRICK / DATA LOSS RISK\n\n"
                "Flash Dry-Run Only does NOT simulate this manual locking action. "
                "After you explicitly type LOCK BOOTLOADER, a REAL lock command will be sent.\n\n"
                "This version does NOT require a matching firmware region, CID, build, "
                "rollback values, partitions, ADB boot record, or same-session flash history. "
                "Only processors identified as MediaTek are blocked from manual locking.\n\n"
                + unknown_processor_warning +
                "The previously reported success on one XT2611-1 does not establish "
                "compatibility on other firmware or devices. Cross-region, modified, "
                "incomplete or mixed firmware can become permanently unbootable after lock. "
                "User data may be wiped and ordinary Fastboot recovery may become impossible.\n\n"
                "Proceed only after checking the full firmware and a recovery plan yourself. "
                "No automatic erase, retry or reboot. Exactly one lock command will be sent.\n\n"
                "Type LOCK BOOTLOADER to confirm:"
            )
            accepted = simpledialog.askstring("Confirm manual bootloader lock", warning,
                                               parent=self.root) == "LOCK BOOTLOADER"
            if not accepted:
                self._finish_quick_command()
                return

            def execute():
                try:
                    # One final platform and device check, but no firmware/session gate.
                    _, fresh_args = fresh()
                    if fresh_args != args or not self._target_present(fb, serial):
                        raise ValueError("Selected device or command changed before execution.")
                    rc, _ = self._run_subprocess([fb, "-s", serial, *args], log_output=True, timeout=120)
                    if rc != 0:
                        raise RuntimeError("Lock command failed or timed out. Inspect device state before any retry.")
                    self.restoration_receipts.pop(serial, None)
                    self._log("Manual lock command returned OKAY. Boot Android and select Verify Locked Boot (ADB) to establish the actual locked boot state.", "warn")
                    self.root.after(0, self._set_offline)
                except Exception as exc:
                    self.root.after(0, lambda exc=exc: fail(exc))
                finally:
                    self.root.after(0, self._finish_quick_command)

            threading.Thread(target=execute, daemon=True).start()

        def check():
            try:
                props, args = fresh()
                processor = manual_lock_chipset(props)
                self._log(f"Manual lock chipset classification: {processor}. Only detected MediaTek is excluded; unidentified chips are NOT verified safe.", "warn")
                self.root.after(0, lambda: confirm(props, args))
            except Exception as exc:
                self.root.after(0, lambda exc=exc: fail(exc))
                self.root.after(0, self._finish_quick_command)

        threading.Thread(target=check, daemon=True).start()

    def verify_locked_boot(self) -> None:
        """Only ADB getprop reads; never sends lock, flash, reboot or erase."""
        if self.quick_busy or self.is_flashing or self.refresh_busy:
            messagebox.showinfo("Device busy", "Finish the running device operation first.", parent=self.root)
            return
        self.quick_busy = True
        adb = self.adb_path

        def worker():
            try:
                rc, devices = self._run_subprocess([adb, "devices"], log_output=False, timeout=6)
                if rc != 0:
                    raise ValueError("ADB device list unavailable.")
                states = [(parts[0], parts[1]) for line in devices.splitlines()
                          if len(parts := line.strip().split()) >= 2
                          and parts[1] in ("device", "unauthorized", "offline", "recovery", "sideload")]
                if len(states) != 1 or states[0][1] != "device":
                    raise ValueError("Connect exactly one authorized Android ADB device (not Fastboot).")
                serial = states[0][0]
                props = {}
                for key in ("sys.boot_completed", "ro.boot.flash.locked", "ro.boot.verifiedbootstate",
                            "ro.build.fingerprint", "ro.carrier", "ro.boot.slot_suffix"):
                    rc, value = self._run_subprocess([adb, "-s", serial, "shell", "getprop", key],
                                                     log_output=False, timeout=6)
                    if rc != 0:
                        raise ValueError(f"Could not read {key}.")
                    props[key] = value.strip()
                report = locked_boot_report(props)
                path = self.logs_dir / ("LockedBootVerification_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".txt")
                path.write_text(report + "\n", encoding="utf-8")
                self._log(f"Read-only locked-boot report saved locally: {path.name}", "success")
                self.root.after(0, lambda report=report: messagebox.showinfo(
                    "Read-only locked-boot verification", report, parent=self.root))
            except (OSError, ValueError) as exc:
                self._log(f"Read-only locked-boot verification unavailable: {exc}", "warn")
                self.root.after(0, lambda exc=exc: messagebox.showwarning(
                    "Locked-boot report unavailable", str(exc), parent=self.root))
            finally:
                self.root.after(0, self._finish_quick_command)

        threading.Thread(target=worker, daemon=True).start()

    def apply_carrier_channel(self) -> None:
        channel = self.carrier_select_var.get().strip()
        if not TOKEN.fullmatch(channel):
            return
        if messagebox.askyesno("Confirm carrier change", "Changing carrier configuration may affect network service. Proceed?", parent=self.root):
            self._run_quick_cmd(["oem", "config", "carrier", channel])

    def erase_carrier_channel(self) -> None:
        if messagebox.askyesno("Confirm carrier erase", "This may affect network service. Proceed?", parent=self.root):
            self._run_quick_cmd(["erase", "carrier"])

    def erase_modemst_dialog(self) -> None:
        messagebox.showwarning("Modem NV erase blocked", "Erasing modem NV partitions can permanently affect network operation. This release does not perform this operation automatically.", parent=self.root)

    def start_flash_sequence(self) -> None:
        if self.is_flashing or self.quick_busy:
            return
        is_dry = self.dry_run_var.get()
        if self._checksum_busy:
            messagebox.showinfo("Integrity verification running", "Wait for background MD5 verification to finish before starting.", parent=self.root)
            return
        if not self.loaded_xml:
            messagebox.showerror("No manifest", "Load a firmware XML first.", parent=self.root)
            return
        self._recompute_step_states()
        active = [dict(s) for s in self.steps if s["enabled"]]
        if not active:
            messagebox.showinfo("No Steps Enabled", "No valid enabled steps are available.", parent=self.root)
            return
        folder = self.loaded_xml.parent
        fb = self.fastboot_bin_var.get().strip() or self.fastboot_path
        serial = self.device_serial if self.conn_mode == "FASTBOOT" else ""
        vb = self.vbmeta_mode_var.get()
        legacy = self.arb_safe_var.get()
        service = "servicefile" in self.loaded_xml.name.lower()
        restoration = (not is_dry and not legacy and self.loaded_xml_hash == AVR_CN_MANIFEST
                       and self.device_carrier.casefold() == "teleu")
        conversion = (not is_dry and self.loaded_xml_hash == AVR_GLOBAL_MANIFEST
                      and self.device_codename.casefold() == "avr" and self.device_carrier.casefold() == "retcn")
        global_refresh = (not is_dry and self.loaded_xml_hash == AVR_GLOBAL_MANIFEST
                          and self.device_codename.casefold() == "avr" and self.device_carrier.casefold() == "teleu")
        try:
            if hashlib.sha256(self.loaded_xml.read_text(encoding="utf-8-sig").encode("utf-8")).hexdigest() != self.loaded_xml_hash:
                raise ValueError("XML changed after loading. Reload it before proceeding.")
            for step in self.steps:
                if step["enabled"] or (not is_dry and not (legacy and legacy_skip_reason(step, vb, service))):
                    step_args(step, folder, vb)
            if not is_dry:
                if self.refresh_busy or not serial or serial == "N/A":
                    raise ValueError("Wait for Fastboot detection to finish with exactly one connected device.")
                if conversion:
                    avr_global_plan(self.loaded_xml_hash, self.fw_model, active, vb, legacy)
                    avr_global_identity(self.last_device_props, self.device_ril)
                    # Exact source build and pinned target AVB images were examined.
                    # A date estimate alone is not used as rollback evidence.
                    if self.fw_patch_source not in ("explicit XML", "AVB system property"):
                        raise ValueError("Reference target security patch must be available from AVB or XML.")
                    if parse_security_patch_tuple(self.fw_patch_var.get()) != (2026, 10, 1):
                        raise ValueError("Unexpected target security patch.")
                    if self.device_patch_source in ("device", "adb-cache") and parse_security_patch_tuple(self.device_sec_patch) != (2026, 10, 1):
                        raise ValueError("Reported source patch conflicts with reference China build.")
                elif global_refresh:
                    avr_global_plan(self.loaded_xml_hash, self.fw_model, active, vb, legacy)
                    # The XML's avr_g is a variant, while this exact phone uses
                    # the Fastboot product avr. No broad model alias is allowed.
                    avr_global_refresh_identity(self.last_device_props, self.device_ril,
                        fastboot_numeric("partition-size:super: " + self.last_device_props.get("super-size", ""), "partition-size:super"))
                    if self.fw_patch_source not in ("explicit XML", "AVB system property") or parse_security_patch_tuple(self.fw_patch_var.get()) != (2026, 10, 1):
                        raise ValueError("Exact Global refresh target security patch not verified.")
                elif legacy:
                    if self.device_bl_state != "UNLOCKED":
                        raise ValueError("Experimental legacy mode requires an explicitly unlocked bootloader. Your locked or unknown device cannot use live legacy flashing.")
                    legacy_preflight(self.last_device_props, self.fw_model)
                    if service or not any(s["operation"] == "erase" and s["partition"] == "userdata" for s in active):
                        raise ValueError("Experimental downgrade requires a full flashfile with userdata erase; back up first.")
                    if vb not in ("normal", "skip", "disable_verity"):
                        raise ValueError("Unknown vbmeta mode.")
                elif restoration:
                    avr_restore_plan(self.loaded_xml_hash, self.fw_model, active, vb, legacy)
                    avr_restore_identity(self.last_device_props, self.device_ril)
                    # Only the pinned alias may bypass the strict exact-product check.
                    flash_preflight(self.device_sec_patch, self.fw_patch_var.get(), self.device_patch_source,
                                    self.fw_patch_source, "avr_cn", self.fw_model, vb, False)
                else:
                    flash_preflight(self.device_sec_patch, self.fw_patch_var.get(), self.device_patch_source,
                                    self.fw_patch_source, self.device_codename, self.fw_model, vb, False)
                    car = self.fw_carrier_var.get().replace("FW Carrier:", "").strip().lower()
                    if car not in ("", "unknown") and self.device_carrier not in ("", "N/A", "unknown") and car != self.device_carrier.lower():
                        raise ValueError("Firmware carrier differs from device carrier. Cross-flashing is blocked.")
                if not any(s["operation"] == "flash" for s in active):
                    raise ValueError("No flash images are selected.")
                if any(s["operation"] == "flash" and not s["md5"] for s in active):
                    raise ValueError("Every live flash image needs an XML MD5. Missing checksums cannot be verified.")
                for step in self.steps:
                    allowed_skip = bool(legacy_skip_reason(step, vb, service)) if legacy else (service and step["operation"] == "erase" and step["partition"] in DATA_ERASE)
                    if step["enabled"] == allowed_skip:
                        raise ValueError("Unexpected partial sequence or selected protected step. Reload the manifest and use the displayed profile exclusions only.")
                for i, step in enumerate(active):
                    args = step_args(step, folder, vb)
                    if args == ["reboot"] and i != len(active) - 1:
                        raise ValueError("Reboot to system is only allowed as the final step.")
        except (ValueError, OSError) as exc:
            self._log(str(exc), "error")
            messagebox.showerror("Preflight blocked", str(exc), parent=self.root)
            return
        if not is_dry:
            self.quick_busy = True
            try:
                if global_refresh:
                    confirmed = simpledialog.askstring("Experimental exact Global stock reflash",
                        "This is the exact A171WWH.15-43 Global firmware already installed on the 512GB XT2611-1 PRC hardware, not a new China-to-Global conversion. The bootloader product avr differs from XML variant avr_g by design. Only the pinned 52-step stock XML with normal vbmeta is accepted. ALL USER DATA WILL BE ERASED. GPT, bootloader, radio and all 26 super chunks will be rewritten; a failure may brick the phone. The Global firmware CID differs from the original hardware CID. This does NOT make relocking safe. No automatic relock or reboot.\n\n"
                        "Proceed only with independent stock authenticity, backup, rollback and recovery verification. Type REFLASH EXACT GLOBAL to authorize this full reflash:",
                        parent=self.root) == "REFLASH EXACT GLOBAL"
                elif conversion:
                    confirmed = simpledialog.askstring("Experimental AVR China-to-Global conversion",
                        "XT2611-1 / PRC / 512 GB / China A171WWH.42-35-16 to Global A171WWH.15-43. This is NOT a validated safe conversion. It WILL erase user data.\n\n"
                        "The target CID differs (0x0032 vs 0x000B), super shrinks from 26 to 20 GiB, bootloader is a different regional and older build, and radio erases modemst1/2. Two AVB counters match, but low-level rollback, hardware trust, radio and GPT safety remain unverified. A hard brick or loss of network service is possible. Recovery firmware alone may not recover a hard brick.\n\n"
                        "Proceed only after independently verifying firmware authenticity, hardware/partition/bootloader compatibility, rollback and recovery access. Global relock is a separate high-risk experimental option only after verified boot, fresh checks and independent compatibility confirmation. No automatic reboot or relock.\n\n"
                        "Type EXPERIMENTAL GLOBAL to accept these risks:", parent=self.root) == "EXPERIMENTAL GLOBAL"
                elif legacy:
                    omitted = ", ".join(s["partition"] or s["var"] for s in self.steps if not s["enabled"])
                    confirmed = simpledialog.askstring("Experimental legacy downgrade",
                        f"Device: {self.device_codename} / target: {self.fw_model}\n"
                        f"vbmeta: {vb}\nOmitted: {omitted}\n\n"
                        "This is the Gemini-style partial flash, NOT a verified downgrade. It can fail rollback, signature, boot, radio or partition checks and brick the phone. It WILL erase user data. "
                        "Manufacturer cleanup steps may erase device configuration; radio bundles may erase modem data. Modified vbmeta reduces verified boot protection. Do not relock or take OTA updates after a mixed flash. Have exact recovery firmware and backups ready.\n\n"
                        "Type EXPERIMENTAL to accept these risks:", parent=self.root) == "EXPERIMENTAL"
                elif restoration:
                    confirmed = simpledialog.askstring("Experimental original-region AVR restoration",
                        "Reference workflow: XT2611-1, 512 GB, Global teleu to original China retcn, Android 17 A171WWH.42-35-16. Full stock flash, all data erased.\n\n"
                        "Use ONLY if independent factory records establish this device originally shipped as China retcn, with the exact SKU/CID and hardware. Confirm firmware authenticity, full rollback compatibility (two checked RIL counters are not all counters), GPT/storage compatibility and recovery access. The reference package hashes are not manufacturer authentication.\n\n"
                        "After flashing, remain in Fastboot, configure retcn, verify a successful Android boot with ADB and return to bootloader before considering manual relock. No automatic relock. Type RESTORE CN to proceed:",
                        parent=self.root) == "RESTORE CN"
                else:
                    confirmed = messagebox.askyesno("Confirm stock firmware flash",
                        f"Device: {serial} ({self.device_codename})\nManifest: {self.loaded_xml.name}\n\n"
                        "Proceed only if you independently confirmed official stock firmware, exact SKU/CID, carrier and rollback compatibility. "
                        "Patch dates and MD5 are NOT proof of compatibility or authenticity. Manufacturer cleanup steps may erase device configuration; radio bundles can also erase modem data. Data loss is possible. Back up your phone first.\n\nProceed?", parent=self.root)
            finally:
                self.quick_busy = False
            if not confirmed:
                return
        self.is_flashing = True
        self.abort_requested = False
        self.btn_start_flash.config(state="disabled")
        self.btn_abort_flash.config(state="normal")
        self.progress_bar["value"] = 0
        if not is_dry:
            self.relock_session_blocks.add(serial)
            self.restoration_receipts.pop(serial, None)
        plan = (active, is_dry, folder, fb, serial, vb, self.device_codename, legacy, self.fw_model, restoration, conversion, global_refresh)
        threading.Thread(target=self._flash_worker, args=plan, daemon=True).start()

    def abort_flash_sequence(self) -> None:
        if self.is_flashing:
            self.abort_requested = True
            self._log("Abort requested: stopping after the current command; do not unplug the device.", "warn")

    def _verify_file_md5(self, path: Path, expected_md5: str) -> bool:
        h = hashlib.md5()
        with path.open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest().lower() == expected_md5.lower()

    def _flash_worker(self, active_steps, is_dry, fw_dir, fb, serial, vb_mode, product, legacy=False, model="", restoration=False, conversion=False, global_refresh=False) -> None:
        total = len(active_steps)
        started = time.monotonic()
        def status(step, value):
            def apply():
                for original in self.steps:
                    if original["num"] == step["num"]:
                        original["status"] = value
                        break
                self._render_queue_tree()
            self.root.after(0, apply)
        result = "Failed"
        try:
            commands = []
            if conversion or global_refresh:
                if is_dry or restoration or legacy or vb_mode != "normal" or (conversion and global_refresh):
                    raise ValueError("Invalid Global reference execution mode.")
                avr_global_plan(AVR_GLOBAL_MANIFEST, model, active_steps, vb_mode, legacy)
                for name, expected in AVR_GLOBAL_CRITICAL.items():
                    if sha256_file(safe_image_path(fw_dir, name)) != expected:
                        raise ValueError(f"Global reference SHA-256 mismatch: {name}")
                for step in active_steps:
                    if step["operation"] == "flash" and step["partition"] == "super":
                        sparse_expanded_size(safe_image_path(fw_dir, step["filename"]), AVR_GLOBAL_SUPER)
                self._log("All reference super sparse image structures fit the target 20 GiB extent; this does not prove GPT compatibility.", "info")
            if restoration:
                if is_dry or legacy or vb_mode != "normal":
                    raise ValueError("Invalid restoration execution mode.")
                for name, expected in AVR_CN_CRITICAL.items():
                    if sha256_file(safe_image_path(fw_dir, name)) != expected:
                        raise ValueError(f"Reference SHA-256 mismatch: {name}")
            if not is_dry and vb_mode != "normal" and not legacy:
                raise ValueError("Modified vbmeta requires explicit legacy mode.")
            if legacy and any(legacy_skip_reason(step, vb_mode) for step in active_steps):
                raise ValueError("Unexpected protected or omitted step in legacy plan.")
            for step in active_steps:
                if self.abort_requested:
                    result = "Aborted (preflight)"
                    return
                args = step_args(step, fw_dir, vb_mode)
                if step["operation"] == "flash":
                    expected = step["md5"]
                    if expected:
                        if not re.fullmatch(r"[0-9a-fA-F]{32}", expected) or not self._verify_file_md5(Path(args[-1]), expected):
                            status(step, "FAILED (MD5)")
                            raise ValueError(f"MD5 mismatch or invalid checksum: {step['filename']}")
                        status(step, "MD5 verified")
                    elif not is_dry:
                        raise ValueError("Missing MD5")
                commands.append((step, args))
            if not is_dry:
                if not self._target_present(fb, serial):
                    raise ValueError("Fastboot target changed before flashing")
                rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "product"], log_output=False)
                if rc != 0 or normalized_props(out).get("product", "").casefold() != product.casefold():
                    raise ValueError("Connected product changed or could not be verified")
                if legacy:
                    rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "all"], log_output=False, timeout=8)
                    fresh = normalized_props(out) if rc == 0 else {}
                    if fresh.get("product", "").casefold() != product.casefold():
                        raise ValueError("Fresh legacy product check failed.")
                    legacy_preflight(fresh, model)
                if restoration:
                    rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "all"], log_output=False, timeout=8)
                    if rc != 0:
                        raise ValueError("Fresh restoration identity unavailable.")
                    fresh = normalized_props(out)
                    rc, out = self._run_subprocess([fb, "-s", serial, "oem", "read_sv"], log_output=False, timeout=5)
                    if rc != 0:
                        raise ValueError("Fresh restoration rollback counters unavailable.")
                    avr_restore_identity(fresh, parse_ril(out))
                if conversion or global_refresh:
                    rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "all"], log_output=False, timeout=8)
                    if rc != 0:
                        raise ValueError("Fresh reference Global source identity unavailable.")
                    fresh = normalized_props(out)
                    rc, out = self._run_subprocess([fb, "-s", serial, "oem", "read_sv"], log_output=False, timeout=5)
                    if rc != 0:
                        raise ValueError("Fresh rollback counters unavailable.")
                    ril = parse_ril(out)
                    if conversion:
                        avr_global_identity(fresh, ril)
                    rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "partition-size:super"], log_output=False, timeout=5)
                    if rc != 0:
                        raise ValueError("Fresh super size unavailable.")
                    reported_super = fastboot_numeric(out, "partition-size:super")
                    if global_refresh:
                        avr_global_refresh_identity(fresh, ril, reported_super)
                    elif reported_super != AVR_CN_SUPER:
                        raise ValueError("Fresh source super capacity is not 26 GiB.")
                    rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "max-sparse-size"], log_output=False, timeout=5)
                    if rc != 0 or fastboot_numeric(out, "max-sparse-size") != AVR_SPARSE_LIMIT:
                        raise ValueError("Fresh max-sparse-size differs from reference.")
            if not is_dry:
                self.device_patch_cache.pop(serial, None)
                self._save_patch_cache()
            for idx, (step, args) in enumerate(commands, 1):
                if self.abort_requested:
                    result = "Aborted (between steps)"
                    return
                cmd = [fb] + (["-s", serial] if serial and serial != "N/A" else []) + args
                if (conversion or global_refresh) and step["operation"] == "flash" and step["partition"] == "super":
                    # AOSP Fastboot -S constrains resparse transfer size.
                    cmd = [fb, "-s", serial, "-S", str(AVR_SPARSE_LIMIT)] + args
                if is_dry:
                    if vb_mode == "disable_verity" and step["operation"] == "flash" and step["partition"].lower().startswith("vbmeta"):
                        self._log("[DRY-RUN] Experimental modified vbmeta; not proof of compatibility.", "warn")
                    self._log(f"[DRY-RUN] > {' '.join(cmd)}", "cmd")
                    status(step, "Dry-Run OK")
                else:
                    if not self._target_present(fb, serial):
                        raise ValueError("Target disconnected or another device appeared")
                    if step["operation"] == "flash" and not self._verify_file_md5(Path(args[-1]), step["md5"]):
                        raise ValueError("Image changed after preflight")
                    if self.abort_requested:
                        result = "Aborted (between steps)"
                        return
                    if (conversion or global_refresh) and step["operation"] == "flash":
                        name = step["filename"]
                        if name in AVR_GLOBAL_CRITICAL and sha256_file(Path(args[-1])) != AVR_GLOBAL_CRITICAL[name]:
                            raise ValueError("Global reference critical image changed after preflight.")
                        if step["partition"] == "super":
                            sparse_expanded_size(Path(args[-1]), AVR_GLOBAL_SUPER)
                    if restoration and step["operation"] == "flash" and step["filename"] in AVR_CN_CRITICAL:
                        if sha256_file(Path(args[-1])) != AVR_CN_CRITICAL[step["filename"]]:
                            raise ValueError("Reference critical image changed after preflight.")
                    status(step, "Flashing...")
                    rc, output = self._run_subprocess(cmd, log_output=True, timeout=600)
                    if rollback_warning(output):
                        self._log("Anti-rollback downgrade warning: relock is not permitted for this sequence.", "warn")
                        if restoration or conversion:
                            status(step, "FAILED (rollback warning)")
                            raise RuntimeError("Regional reference flash stopped on rollback warning; do not relock.")
                    if rc != 0:
                        status(step, "FAILED")
                        raise RuntimeError(f"Stopped at step #{step['num']}; check device state before retrying.")
                    if (conversion or global_refresh) and args[:2] == ["flash", "partition"]:
                        if not self._target_present(fb, serial):
                            raise ValueError("Target disappeared after GPT write; do not continue.")
                        size_rc, size_out = self._run_subprocess([fb, "-s", serial, "getvar", "partition-size:super"], log_output=False, timeout=5)
                        if size_rc != 0 or fastboot_numeric(size_out, "partition-size:super") != AVR_GLOBAL_SUPER:
                            status(step, "GPT written; size unconfirmed")
                            raise RuntimeError("GPT command returned OKAY but target 20 GiB super capacity not established. Stop; no automatic reboot or retry.")
                        self._log("Post-GPT super capacity is 20 GiB. Full partition compatibility remains unverified.", "info")
                    if args in (["reboot-bootloader"], ["reboot", "bootloader"], ["reboot", "fastboot"]):
                        # Allow USB re-enumeration, then require same target and requested mode.
                        time.sleep(2)
                        deadline = time.monotonic() + 60
                        while time.monotonic() < deadline:
                            if self.abort_requested:
                                result = "Aborted (after reboot)"
                                return
                            if self._target_present(fb, serial):
                                rc, out = self._run_subprocess([fb, "-s", serial, "getvar", "is-userspace"], log_output=False, timeout=5)
                                want = "yes" if args == ["reboot", "fastboot"] else "no"
                                if rc == 0 and normalized_props(out).get("is-userspace", "").lower() == want:
                                    break
                            time.sleep(1)
                        else:
                            raise RuntimeError("Timed out waiting for expected Fastboot mode")
                    status(step, "OKAY")
                pct = int(idx * 100 / total)
                self.root.after(0, lambda p=pct, i=idx: (self.progress_bar.configure(value=p), self.progress_pct_var.set(f"Step {i}/{total} ({p}%)")))
            if conversion or global_refresh:
                if self.abort_requested or not self._target_present(fb, serial):
                    raise ValueError("Global reference flash completion or target connection not established.")
                self.restoration_receipts[serial] = {"profile": "avr_global", "boot_verified": False, "boot_logged": False, "boot_slot": ""}
                self._log("Global reference XML commands completed. Apply/verify teleu and verify Android boot/network; a future session can observe exact Global ADB boot, but that alone does not prove safe relock. Fresh checks and independent manufacturer trust verification remain required.", "warn")
            if restoration:
                if self.abort_requested or not self._target_present(fb, serial):
                    raise ValueError("Restoration completion or target connection could not be established.")
                self.restoration_receipts[serial] = {"profile": "avr_cn", "boot_verified": False, "boot_logged": False}
                self._log("Reference XML commands completed. Remain in Fastboot; apply retcn, boot Android, refresh ADB, then return to bootloader before manual relock. This is not proof of safe boot or firmware authenticity.", "warn")
            result = ("Dry-run complete" if is_dry else "Commands completed") + f" ({time.monotonic()-started:.1f}s)"
        except Exception as exc:
            self._log(str(exc), "error")
            result = "Failed — see log"
        finally:
            self._log(result, "success" if result.startswith(("Commands completed", "Dry-run complete")) else "error")
            if not is_dry:
                self.root.after(0, self._set_offline)
            self._finish_flash(result)

    def _finish_flash(self, label: str) -> None:
        def _done():
            self.is_flashing = False
            self.btn_start_flash.config(state="normal")
            self.btn_abort_flash.config(state="disabled")
            self.progress_pct_var.set(label)
            self._render_queue_tree()

        self.root.after(0, _done)

    def install_adb_fastboot(self) -> None:
        if self.is_flashing or self.quick_busy or self.refresh_busy:
            return
        self.quick_busy = True
        def _worker():
            self._log("Installing Google Android Platform-Tools (ADB & Fastboot) via winget...", "info")
            rc, _ = self._run_subprocess(
                ["winget", "install", "--id", "Google.PlatformTools", "-e", "--accept-source-agreements", "--accept-package-agreements"],
                log_output=True,
                timeout=120,
            )
            if rc == 0:
                self.adb_path = self._resolve_tool("adb.exe", "adb")
                self.fastboot_path = self._resolve_tool("fastboot.exe", "fastboot")
                self.root.after(0, lambda: (self.fastboot_bin_var.set(self.fastboot_path), self._set_offline(), self._update_prereq_badges()))
            self.root.after(0, lambda: setattr(self, "quick_busy", False))

        threading.Thread(target=_worker, daemon=True).start()

    def install_moto_drivers(self) -> None:
        self._log("Opening official Motorola Mobile USB Drivers download page...", "info")
        webbrowser.open("https://en-us.support.motorola.com/app/usb-drivers")

    def open_download_fw_dialog(self) -> None:
        webbrowser.open("https://mirrors.lolinet.com/firmware/lenomola/")

    def open_logs_folder(self) -> None:
        try:
            os.startfile(str(self.logs_dir))
        except Exception as exc:
            self._log(f"Could not open Logs folder: {exc}", "error")

    def save_log_as(self) -> None:
        dest = filedialog.asksaveasfilename(
            title="Save Console Log As",
            defaultextension=".txt",
            initialfile=self.session_log_path.name,
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")],
        )
        if not dest:
            return
        try:
            content = self.console_text.get("1.0", "end-1c")
            Path(dest).write_text(content, encoding="utf-8")
            self._log(f"Saved console log to {dest}", "success")
        except OSError as exc:
            self._log(f"Failed to save log: {exc}", "error")

    def clear_console(self) -> None:
        self.console_text.configure(state="normal")
        self.console_text.delete("1.0", "end")
        self.console_text.configure(state="disabled")

    def show_setup_guide(self) -> None:
        messagebox.showinfo(
            "First-Time Setup Guide",
            "1. On your Motorola phone, go to Settings -> About -> Device identifiers and tap 'Build number' 7 times.\n"
            "2. Open Settings -> System -> Developer options and enable 'OEM unlocking' and 'USB debugging'.\n"
            "3. Ensure both ADB/Fastboot (Platform-Tools) and Motorola Mobile USB Drivers are installed.\n"
            "4. Boot into Fastboot Mode (Volume Down + Power) and click 'Refresh Device'.",
            parent=self.root,
        )

    def show_about_dialog(self) -> None:
        messagebox.showinfo(
            "About MotoFlasher by Kards",
            f"MotoFlasher by Kards v{VERSION}\nMotorola & selected Lenovo Fastboot Utility\n\nManual bootloader locking is user-directed on confirmed Qualcomm hardware, without cross-region/CID/firmware or session restrictions; MediaTek/unknown chipset is blocked. Adds read-only locked-boot ADB verification. Flashing still uses conservative preflight and checksums. Manual relocking can irreversibly brick a device.",
            parent=self.root,
        )


def main() -> None:
    log_dir = _app_base_dir() / "Logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        log_dir = Path(os.environ.get("TEMP", "."))

    crash_log = log_dir / "startup_error.log"

    def _handle_uncaught(exc_type, exc_value, exc_tb) -> None:
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            crash_log.write_text(details, encoding="utf-8")
        except OSError:
            pass
        try:
            messagebox.showerror("MotoFlasher Error", f"{exc_value}\n\nSaved to:\n{crash_log}")
        except Exception:
            pass

    sys.excepthook = _handle_uncaught

    try:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        root = tk.Tk()
        app = MotoFlasherApp(root)
        root.deiconify()
        root.lift()
        root.mainloop()
    except Exception:
        details = traceback.format_exc()
        try:
            crash_log.write_text(details, encoding="utf-8")
        except OSError:
            pass
        try:
            err_root = tk.Tk()
            err_root.withdraw()
            messagebox.showerror("MotoFlasher Failed to Open", f"Details saved to:\n{crash_log}\n\n{details[-700:]}")
            err_root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()