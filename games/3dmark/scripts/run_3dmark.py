#!/usr/bin/env python3
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
"""3DMark Solar Bay Extreme & Steel Nomad CLI runner for YamVK vs D3DMetal.

Supports single-arm, dual-API, and balanced ABBA performance benchmarks across
both native ARM64 and Rosetta x64 CrossOver bottles, deterministic PNG frame
export, optional window screenshots via CGWindowListCopyWindowInfo +
/usr/sbin/screencapture, isolated per-process CrossOver Wine execution, and
atomic universal libMoltenVK.dylib deployment with lsof inode verification and
unconditional rollback.

Defaults outputs under ./3dmark_results/<workload>/.
"""

import argparse
import ctypes
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import uuid


DEFAULT_CX_HOME = os.path.join(
    os.path.expanduser("~"), "Library", "Application Support", "CrossOver"
)
DEFAULT_CX_MANAGED_BOTTLE_PATH = "/Library/Application Support/CrossOver/Bottles"

BOTTLE_NAME = "3DMark"
WIN_WORKDIR = r"C:\Program Files (x86)\Steam\steamapps\common\3DMark\dlc\solar-bay-extreme-test"
WIN_TMP_DIR = r"C:\ProgramData\UL\3DMark\tmp"

SHOT_CUTS_SEC = [
    0.0, 7.97, 12.00, 14.80, 23.93, 30.33, 36.23, 40.27, 42.67, 44.63, 48.30, 51.90, 60.10
]
TIMEOUT_EXIT_CODE = 124

PE_MACHINE_AMD64 = 0x8664
PE_MACHINE_ARM64 = 0xAA64
PE_MACHINE_ARM64X = 0xA64E
_ARM64_PE_MACHINES = (PE_MACHINE_ARM64, PE_MACHINE_ARM64X)
_X64_PE_MACHINES = (PE_MACHINE_AMD64,)

WORKLOADS = {
    "solarbay": {
        "win_workdir": WIN_WORKDIR,
        "exe_name": "3DMarkSolarBayExtreme.exe",
        "default_preset": "extreme",
        "presets": {
            "extreme": {
                "workload_name_by_api": {"vulkan": "SolarBayXGt1P", "dx12": "SolarBayXGt1P"},
                "config": "configs/pipeline.json",
                "score_scale": 143.0,
                "rendering_resolution": [2560, 1440],
                "expected_swapchain": [2560, 1440],
                "shot_cuts_sec": SHOT_CUTS_SEC,
            },
            "extreme-unlimited": {
                "workload_name_by_api": {"vulkan": "SolarBayXGt1U", "dx12": "SolarBayXGt1U"},
                "config": "configs/pipeline_unlimited.json",
                "score_scale": 143.0,
                "rendering_resolution": [2560, 1440],
                "expected_swapchain": [2560, 1440],
                "shot_cuts_sec": SHOT_CUTS_SEC,
            },
        },
        "uses_rt_mode": True,
        "result_type_prefixes": ("SOLAR_BAY_X_GT1_", "SOLAR_BAY_GT1_"),
        "tmp_prefix": "sbx",
        "out_subdir": "solarbay",
        "window_keywords": ("solar", "3dmark"),
    },
    "steelnomad": {
        "win_workdir": r"C:\Program Files (x86)\Steam\steamapps\common\3DMark\dlc\steel-nomad-test",
        "exe_name": "3DMarkSteelNomad.exe",
        "default_preset": "gt1",
        "presets": {
            "gt1": {
                "workload_name_by_api": {
                    "vulkan": "SteelNomadGt1PVulkan",
                    "dx12": "SteelNomadGt1PDx12",
                },
                "config": "configs/gt1.json",
                "score_scale": 100.0,
                "rendering_resolution": None,
                "expected_swapchain": None,
                "shot_cuts_sec": [],
            },
            "gt1-unlimited": {
                "workload_name_by_api": {
                    "vulkan": "SteelNomadGt1U",
                    "dx12": "SteelNomadGt1U",
                },
                "config": "configs/gt1_unlimited.json",
                "score_scale": 100.0,
                "rendering_resolution": None,
                "expected_swapchain": None,
                "shot_cuts_sec": [],
            },
            "gt1-light": {
                "workload_name_by_api": {
                    "vulkan": "SteelNomadGt1LTVulkan",
                    "dx12": "SteelNomadGt1LTDx12",
                },
                "config": "configs/gt1_light.json",
                "score_scale": 135.0,
                "rendering_resolution": None,
                "expected_swapchain": None,
                "shot_cuts_sec": [],
            },
            "gt1-light-unlimited": {
                "workload_name_by_api": {
                    "vulkan": "SteelNomadGt1LTUVulkan",
                    "dx12": "SteelNomadGt1LTUDx12",
                },
                "config": "configs/gt1_light_unlimited.json",
                "score_scale": 135.0,
                "rendering_resolution": None,
                "expected_swapchain": None,
                "shot_cuts_sec": [],
            },
        },
        "uses_rt_mode": False,
        "result_type_prefixes": ("STEEL_NOMAD",),
        "tmp_prefix": "sn",
        "out_subdir": "steelnomad",
        "window_keywords": ("nomad", "steel", "3dmark"),
    },
}

_ALL_PRESETS = tuple(p for wl in WORKLOADS.values() for p in wl["presets"].keys())
_WINEARCH_RE = re.compile(r'^\s*"WineArch"\s*=\s*"([^"]+)"\s*$')

SANITIZE_BOTTLE_KEYS = (
    "MVK_CONFIG_USE_MTLHEAP",
    "MVK_CONFIG_DISABLE_BINARY_ARCHIVES",
    "MVK_CONFIG_SHADER_DUMP_DIR",
)

_SCRUB_PREFIXES = ("MTL_", "MVK_", "VK_", "DXGI_", "D3DM_", "GST_", "FEX_", "DYLD_")
_SCRUB_EXACT = {
    "CX_ALT_LOADER_SOCKET",
    "CX_WINEWRAPPER_ALT_LOADER_SOCKET",
    "CX_INITIALIZED",
    "CX_ROOT",
    "CX_HOME",
    "CX_BOTTLE",
    "CX_BOTTLE_PATH",
    "CX_MANAGED_BOTTLE_PATH",
    "CX_GRAPHICS_BACKEND",
    "CX_GRAPHICS_BACKEND_VERSION",
    "CX_ACTIVE_GRAPHICS_BACKEND",
    "CX_DEBUGMSG",
    "CX_WINELOADER",
    "CX_WINDOWS_VERSION",
    "CX_LOG",
    "WINEPREFIX",
    "WINEMSYNC",
    "WINEESYNC",
    "WINEDEBUG",
    "WINELOADER",
    "WINESERVER",
    "WINEDLLPATH",
    "WINEDLLOVERRIDES",
    "WINEWRAPPER",
    "DOTNET_EnableWriteXorExecute",
    "ROSETTA_ADVERTISE_AVX",
    "PYTHONPATH",
}

_PROGRESS_PCT_RE = re.compile(r'"progressPercentage"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
_ENV_LINE_RE = re.compile(r'^(?:"([^"]+)"|([A-Za-z_][A-Za-z0-9_]*))\s*=')


class _SignalAbort(BaseException):
    """Raised cleanly on SIGINT/SIGTERM so try/finally restores dylibs."""

    def __init__(self, signum):
        super().__init__(f"received signal {signum}")
        self.signum = signum


# ---------- Path Resolution & Small Utilities ----------


def normalize_cx_root(path):
    abs_path = os.path.abspath(path)
    nested = os.path.join(abs_path, "Contents", "SharedSupport", "CrossOver")
    if os.path.isdir(nested):
        return nested
    return abs_path


def resolve_default_cx_root():
    env_root = os.environ.get("CX_ROOT", "").strip()
    if env_root:
        return normalize_cx_root(env_root)
    candidates = (
        os.path.join(os.path.expanduser("~"), "Applications", "CrossOver.app", "Contents", "SharedSupport", "CrossOver"),
        os.path.join("/Applications", "CrossOver.app", "Contents", "SharedSupport", "CrossOver"),
    )
    for cand in candidates:
        if os.path.isdir(cand):
            return cand
    return candidates[1]


def resolve_default_bottle_dir():
    env_dir = os.environ.get("CX_BOTTLE_DIR", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    env_bp = os.environ.get("CX_BOTTLE_PATH", "").strip()
    if env_bp:
        if os.path.isfile(os.path.join(env_bp, "cxbottle.conf")):
            return os.path.abspath(env_bp)
        return os.path.abspath(os.path.join(env_bp, BOTTLE_NAME))
    return os.path.join(
        os.path.expanduser("~"), "Library", "Application Support", "CrossOver", "Bottles", BOTTLE_NAME
    )


def read_pe_machine(path):
    """Read COFF Machine uint16 from a PE file header, or None if missing/invalid."""
    try:
        with open(path, "rb") as fh:
            mz = fh.read(64)
            if len(mz) < 64 or mz[:2] != b"MZ":
                return None
            pe_off = struct.unpack_from("<I", mz, 0x3C)[0]
            fh.seek(pe_off)
            pe = fh.read(6)
            if len(pe) < 6 or pe[:4] != b"PE\x00\x00":
                return None
            return struct.unpack_from("<H", pe, 4)[0]
    except OSError:
        return None


def detect_bottle_arch(bottle_dir):
    """Detect bottle WineArch from <bottle_dir>/cxbottle.conf ('arm64' or 'x64')."""
    conf_path = os.path.join(os.path.abspath(bottle_dir), "cxbottle.conf")
    if not os.path.isfile(conf_path):
        return "x64"
    in_bottle_section = False
    try:
        with open(conf_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    in_bottle_section = stripped.lower() == "[bottle]"
                    continue
                if not in_bottle_section or stripped.startswith(";"):
                    continue
                m = _WINEARCH_RE.match(stripped)
                if m:
                    return "arm64" if m.group(1).strip().lower() == "arm64" else "x64"
    except OSError:
        return "x64"
    return "x64"


def resolve_bottle_arch(arch_arg, bottle_dir):
    if arch_arg in ("arm64", "x64"):
        return arch_arg
    return detect_bottle_arch(bottle_dir)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def win_to_unix_path(bottle_dir, win_path):
    p = win_path.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":
        drive = p[0].lower()
        rest = p[2:].lstrip("/")
        if drive == "c":
            return os.path.join(bottle_dir, "drive_c", rest)
        return os.path.join(bottle_dir, "dosdevices", f"{drive}:", rest)
    return p


def atomic_write_text(dst_path, content, mode=0o644):
    parent = os.path.dirname(os.path.abspath(dst_path)) or "."
    os.makedirs(parent, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=parent,
            prefix=f".{os.path.basename(dst_path)}.tmp.",
            delete=False,
            encoding="utf-8",
        ) as fh:
            tmp_path = fh.name
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst_path)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def atomic_copy_file(src_path, dst_path, mode=None):
    parent = os.path.dirname(os.path.abspath(dst_path)) or "."
    os.makedirs(parent, exist_ok=True)
    if mode is None:
        mode = os.stat(src_path).st_mode & 0o777
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=parent,
            prefix=f".{os.path.basename(dst_path)}.tmp.",
            delete=False,
        ) as dst_fh:
            tmp_path = dst_fh.name
            with open(src_path, "rb") as src_fh:
                while True:
                    chunk = src_fh.read(1024 * 1024)
                    if not chunk:
                        break
                    dst_fh.write(chunk)
            dst_fh.flush()
            os.fsync(dst_fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst_path)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def percentile_sorted(sorted_vals, pct):
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    pos = (float(pct) / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]))


# ---------- System Telemetry (Pure stdlib ctypes / pmset) ----------


def read_thermal_state():
    """Read NSProcessInfo.processInfo.thermalState via Foundation/libobjc ctypes."""
    try:
        libobjc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        libobjc.objc_getClass.argtypes = [ctypes.c_char_p]
        libobjc.objc_getClass.restype = ctypes.c_void_p
        libobjc.sel_registerName.argtypes = [ctypes.c_char_p]
        libobjc.sel_registerName.restype = ctypes.c_void_p
        msg_id = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(
            ("objc_msgSend", libobjc)
        )
        msg_long = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(
            ("objc_msgSend", libobjc)
        )
        cls = libobjc.objc_getClass(b"NSProcessInfo")
        if not cls:
            return None
        info = msg_id(cls, libobjc.sel_registerName(b"processInfo"))
        if not info:
            return None
        return int(msg_long(info, libobjc.sel_registerName(b"thermalState")))
    except OSError:
        return None


def parse_pmset_telemetry(pm_ps_stdout, pm_g_stdout):
    ac_power = "AC Power" in pm_ps_stdout
    power_source = "AC Power" if ac_power else ("Battery Power" if "Battery Power" in pm_ps_stdout else "unknown")
    m_pm = re.search(r"\bpowermode\s+(\d+)\b", pm_g_stdout)
    powermode = int(m_pm.group(1)) if m_pm else None
    return {
        "ac_power": ac_power,
        "power_source": power_source,
        "powermode": powermode,
    }


def read_power_info():
    try:
        pm_ps = subprocess.run(["/usr/bin/pmset", "-g", "ps"], capture_output=True, text=True, timeout=5.0)
        pm_g = subprocess.run(["/usr/bin/pmset", "-g"], capture_output=True, text=True, timeout=5.0)
        return parse_pmset_telemetry(pm_ps.stdout or "", pm_g.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return {"ac_power": False, "power_source": "unknown", "powermode": None}


def read_display_info():
    """Read main display resolution and refresh rate via CoreGraphics ctypes."""
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGMainDisplayID.argtypes = []
        cg.CGMainDisplayID.restype = ctypes.c_uint32
        cg.CGDisplayPixelsWide.argtypes = [ctypes.c_uint32]
        cg.CGDisplayPixelsWide.restype = ctypes.c_size_t
        cg.CGDisplayPixelsHigh.argtypes = [ctypes.c_uint32]
        cg.CGDisplayPixelsHigh.restype = ctypes.c_size_t
        cg.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
        cg.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
        cg.CGDisplayModeGetPixelWidth.argtypes = [ctypes.c_void_p]
        cg.CGDisplayModeGetPixelWidth.restype = ctypes.c_size_t
        cg.CGDisplayModeGetPixelHeight.argtypes = [ctypes.c_void_p]
        cg.CGDisplayModeGetPixelHeight.restype = ctypes.c_size_t
        cg.CGDisplayModeGetRefreshRate.argtypes = [ctypes.c_void_p]
        cg.CGDisplayModeGetRefreshRate.restype = ctypes.c_double
        cg.CGDisplayModeRelease.argtypes = [ctypes.c_void_p]
        cg.CGDisplayModeRelease.restype = None

        did = int(cg.CGMainDisplayID())
        lw = int(cg.CGDisplayPixelsWide(did))
        lh = int(cg.CGDisplayPixelsHigh(did))
        mode = cg.CGDisplayCopyDisplayMode(did)
        pw, ph, hz = lw, lh, 0.0
        if mode:
            try:
                pw = int(cg.CGDisplayModeGetPixelWidth(mode))
                ph = int(cg.CGDisplayModeGetPixelHeight(mode))
                hz = float(cg.CGDisplayModeGetRefreshRate(mode))
            finally:
                cg.CGDisplayModeRelease(mode)
        return {
            "display_id": did,
            "logical_width": lw,
            "logical_height": lh,
            "pixel_width": pw,
            "pixel_height": ph,
            "refresh_hz": hz,
        }
    except OSError:
        return None


def list_onscreen_windows():
    """Query on-screen WindowServer windows via CGWindowListCopyWindowInfo."""
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFDictionaryGetValue.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFNumberGetValue.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    cf.CFRelease.restype = None
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cg.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p

    k_utf8 = 0x08000100
    k_num = cf.CFStringCreateWithCString(None, b"kCGWindowNumber", k_utf8)
    k_pid = cf.CFStringCreateWithCString(None, b"kCGWindowOwnerPID", k_utf8)
    k_own = cf.CFStringCreateWithCString(None, b"kCGWindowOwnerName", k_utf8)
    k_nm = cf.CFStringCreateWithCString(None, b"kCGWindowName", k_utf8)
    k_lyr = cf.CFStringCreateWithCString(None, b"kCGWindowLayer", k_utf8)
    k_alp = cf.CFStringCreateWithCString(None, b"kCGWindowAlpha", k_utf8)
    k_bnd = cf.CFStringCreateWithCString(None, b"kCGWindowBounds", k_utf8)
    k_w = cf.CFStringCreateWithCString(None, b"Width", k_utf8)
    k_h = cf.CFStringCreateWithCString(None, b"Height", k_utf8)
    arr = None
    try:
        arr = cg.CGWindowListCopyWindowInfo(1, 0)  # kCGWindowListOptionOnScreenOnly, kCGNullWindowID
        if not arr:
            return []
        cnt = int(cf.CFArrayGetCount(arr))

        def _cf_str(ptr):
            if not ptr:
                return ""
            buf = ctypes.create_string_buffer(512)
            return buf.value.decode("utf-8", "replace") if cf.CFStringGetCString(ptr, buf, 512, k_utf8) else ""

        def _cf_int(ptr):
            if not ptr:
                return None
            val = ctypes.c_int64()
            return int(val.value) if cf.CFNumberGetValue(ptr, 4, ctypes.byref(val)) else None

        def _cf_dbl(ptr):
            if not ptr:
                return None
            val = ctypes.c_double()
            return float(val.value) if cf.CFNumberGetValue(ptr, 6, ctypes.byref(val)) else None

        rows = []
        for idx in range(cnt):
            d = cf.CFArrayGetValueAtIndex(arr, idx)
            if not d:
                continue
            wid = _cf_int(cf.CFDictionaryGetValue(d, k_num))
            pid = _cf_int(cf.CFDictionaryGetValue(d, k_pid))
            own = _cf_str(cf.CFDictionaryGetValue(d, k_own))
            nm = _cf_str(cf.CFDictionaryGetValue(d, k_nm))
            lyr = _cf_int(cf.CFDictionaryGetValue(d, k_lyr)) or 0
            alp = _cf_dbl(cf.CFDictionaryGetValue(d, k_alp))
            bnd = cf.CFDictionaryGetValue(d, k_bnd)
            w = _cf_dbl(cf.CFDictionaryGetValue(bnd, k_w)) if bnd else 0.0
            h = _cf_dbl(cf.CFDictionaryGetValue(bnd, k_h)) if bnd else 0.0
            rows.append({
                "wid": wid,
                "owner_pid": pid,
                "owner_name": own,
                "name": nm,
                "layer": lyr,
                "alpha": 1.0 if alp is None else alp,
                "width": w or 0.0,
                "height": h or 0.0,
            })
        return rows
    finally:
        for k in (k_num, k_pid, k_own, k_nm, k_lyr, k_alp, k_bnd, k_w, k_h):
            if k:
                cf.CFRelease(k)
        if arr:
            cf.CFRelease(arr)


def select_target_window(windows, child_pid=None, pgid_pids=None, keywords=("solar", "nomad", "steel", "3dmark")):
    """Rank on-screen windows to pick the 3DMark render window ID."""
    pgid_set = set(pgid_pids or [])
    cands = []
    for w in windows:
        wid = w.get("wid")
        width = float(w.get("width") or 0.0)
        height = float(w.get("height") or 0.0)
        alpha = float(w.get("alpha") or 0.0)
        if not wid or wid <= 0 or width < 200.0 or height < 200.0 or alpha <= 0.0:
            continue
        opid = w.get("owner_pid")
        own = (w.get("owner_name") or "").lower()
        name = (w.get("name") or "").lower()
        if own == "window server":
            continue
        tier = 0
        if child_pid is not None and opid == child_pid:
            tier = 3
        elif opid in pgid_set:
            tier = 2
        elif any(k in name or k in own for k in keywords):
            tier = 1
        if tier > 0:
            cands.append((tier, width * height, int(wid), w))
    if not cands:
        return None
    cands.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return cands[0][3]


def capture_window_screenshot(wid, out_png):
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    res = subprocess.run(
        ["/usr/sbin/screencapture", "-x", "-o", "-l", str(int(wid)), out_png],
        capture_output=True,
        text=True,
        timeout=15.0,
    )
    if res.returncode != 0 or not os.path.isfile(out_png) or os.path.getsize(out_png) == 0:
        raise RuntimeError(f"screencapture failed (rc={res.returncode}): {res.stderr.strip()}")
    return out_png


def wait_for_target_thermal(target_thermal, max_wait_s=480.0, poll_s=5.0):
    if target_thermal is None or target_thermal < 0:
        return read_thermal_state()
    start = time.monotonic()
    while True:
        st = read_thermal_state()
        if st is None:
            return None
        if st <= target_thermal:
            return st
        elapsed = time.monotonic() - start
        if elapsed >= max_wait_s:
            raise RuntimeError(
                f"thermalState={st} stayed above target_thermal={target_thermal} for {elapsed:.1f}s"
            )
        step = min(poll_s, max(0.05, max_wait_s - elapsed))
        print(
            f"[3dmark] waiting for thermalState <= {target_thermal} (current={st}, elapsed={elapsed:.0f}s/{max_wait_s:.0f}s)",
            file=sys.stderr,
            flush=True,
        )
        time.sleep(step)


# ---------- Bottle Sanitizer ----------


def sanitize_bottle_conf(conf_path):
    """Atomically strip stale debug override keys from [EnvironmentVariables] of conf_path."""
    if not os.path.isfile(conf_path):
        raise FileNotFoundError(f"bottle conf not found: {conf_path}")
    real_path = os.path.realpath(conf_path)
    orig_mode = os.stat(real_path).st_mode & 0o777
    with open(real_path, "r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    lines = raw.splitlines(keepends=True)
    in_env = False
    kept = []
    removed = []
    target_set = set(SANITIZE_BOTTLE_KEYS)

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_env = stripped[1:-1].strip().lower() == "environmentvariables"
            kept.append(line)
            continue
        if in_env and stripped and not stripped.startswith(";") and not stripped.startswith("#"):
            m = _ENV_LINE_RE.match(stripped)
            if m:
                key = m.group(1) or m.group(2)
                if key in target_set:
                    removed.append(key)
                    continue
        kept.append(line)

    changed = len(removed) > 0
    if changed:
        atomic_write_text(real_path, "".join(kept), mode=orig_mode)
    return {"path": real_path, "removed": removed, "changed": changed}


# ---------- JSON & Isolated Env Builders ----------


def build_workload_payload(
    preset,
    api,
    rt_mode="pipeline",
    loop_frame=None,
    mode="perf",
    frame_range=None,
    frame_stride=1,
    frame_out_prefix=None,
    offscreen_mosaic=False,
    workload="solarbay",
):
    if workload not in WORKLOADS:
        raise ValueError(f"unknown workload: {workload}")
    wl = WORKLOADS[workload]
    presets = wl["presets"]
    if preset not in presets:
        raise ValueError(f"unknown preset {preset!r} for workload {workload!r}")
    if api not in ("vulkan", "dx12"):
        raise ValueError(f"backend must be vulkan or dx12, got {api!r}")
    if wl["uses_rt_mode"] and rt_mode not in ("pipeline", "inline"):
        raise ValueError(f"rt_mode must be pipeline or inline, got {rt_mode!r}")

    p = presets[preset]
    payload = {
        "workload_name": p["workload_name_by_api"][api],
        "backend": api,
        "config": p["config"],
        "asset_root": "./",
        "fullscreen": True,
        "fullscreen_borderless": True,
        "vsync": False,
        "disable_shader_compilation": True,
        "enable_debug_log": False,
        "loop": False,
        "loop_count": -1,
    }
    if p.get("rendering_resolution") is not None:
        payload["rendering_resolution"] = list(p["rendering_resolution"])
    if wl["uses_rt_mode"]:
        payload["rt_impl_type"] = rt_mode
        payload["disable_async"] = False
    if loop_frame is not None:
        if offscreen_mosaic:
            raise ValueError("--offscreen-mosaic cannot be combined with --loop-frame")
        payload["loop"] = True
        payload["loop_count"] = -1
        payload["loop_single_frame"] = int(loop_frame)
    if offscreen_mosaic:
        payload["offscreen_mosaic"] = True
        payload["fixed_fps"] = 30
    if mode == "frames":
        if frame_range is None or not frame_out_prefix:
            raise ValueError("frames mode requires frame_range and frame_out_prefix")
        a, b = frame_range
        temporal_warmup = min(int(a), 8)
        payload.update(
            {
                "enable_frame_output": True,
                "warmup_frames": temporal_warmup,
                "frame_sequence_begin": int(a) - temporal_warmup,
                "frame_sequence_end": int(b),
                "frame_output_rate": int(frame_stride),
                "frame_output_format": "png",
                "fixed_fps": 30,
                "frame_output_file_name": frame_out_prefix,
            }
        )
    return payload


def parse_mvk_env_list(items):
    overrides = {}
    for raw in items or []:
        if "=" not in raw:
            raise ValueError(f"--mvk-env must be KEY=VAL, got {raw!r}")
        k, v = raw.split("=", 1)
        if not k or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
            raise ValueError(f"invalid env key in --mvk-env: {k!r}")
        overrides[k] = v
    return overrides


def build_isolated_env(
    bottle_dir,
    cx_root,
    cx_home=DEFAULT_CX_HOME,
    cx_bottle_path=None,
    cx_managed_bottle_path=DEFAULT_CX_MANAGED_BOTTLE_PATH,
    mvk_env=None,
    arch=None,
):
    """Build clean per-process environment omitting MTL_*/MVK_*/VK_*/DXGI_*/D3DM_*/socket vars."""
    env = {}
    for k, v in os.environ.items():
        if k in _SCRUB_EXACT or any(k.startswith(pfx) for pfx in _SCRUB_PREFIXES):
            continue
        env[k] = v

    bottle_dir_abs = os.path.abspath(bottle_dir)
    cx_root_abs = os.path.abspath(cx_root)
    cx_home_abs = os.path.abspath(cx_home)
    if cx_bottle_path is None:
        cx_bottle_path_abs = os.path.dirname(bottle_dir_abs)
    else:
        cx_bottle_path_abs = os.path.abspath(cx_bottle_path)

    eff_arch = resolve_bottle_arch(arch or "auto", bottle_dir_abs)
    if eff_arch == "arm64":
        app_loader = os.path.join(cx_root_abs, "lib", "wine", "aarch64-unix", "wine.app", "Contents", "MacOS", "wine")
        plain_loader = os.path.join(cx_root_abs, "lib", "wine", "aarch64-unix", "wine")
        wineloader = app_loader if (os.path.exists(app_loader) or not os.path.exists(plain_loader)) else plain_loader
        wineserver = os.path.join(cx_root_abs, "bin", "wineserver-arm64")
        winewrapper = os.path.join(cx_root_abs, "lib", "wine", "aarch64-windows", "winewrapper.exe")
        winedllpath = ":".join(
            [
                os.path.join(cx_root_abs, "lib", "wine", "aarch64-windows"),
                os.path.join(cx_root_abs, "lib", "wine", "i386-windows"),
                os.path.join(cx_root_abs, "lib", "wine"),
            ]
        )
        gst_plugin_path = os.path.join(cx_root_abs, "lib", "aarch64", "gstreamer-1.0")
        gst_registry = os.path.join(cx_home_abs, "gstreamer-1.0-registry.aarch64.bin")
    else:
        wineloader = os.path.join(cx_root_abs, "lib", "wine", "x86_64-unix", "wine")
        wineserver = os.path.join(cx_root_abs, "bin", "wineserver-x86")
        winewrapper = os.path.join(cx_root_abs, "lib", "wine", "x86_64-windows", "winewrapper.exe")
        winedllpath = ":".join(
            [
                os.path.join(cx_root_abs, "lib", "wine", "x86_64-windows"),
                os.path.join(cx_root_abs, "lib", "wine", "i386-windows"),
                os.path.join(cx_root_abs, "lib", "wine"),
            ]
        )
        gst_plugin_path = os.path.join(cx_root_abs, "lib", "x86_64", "gstreamer-1.0")
        gst_registry = os.path.join(cx_home_abs, "gstreamer-1.0-registry.x86_64.bin")
    cx_bin = os.path.join(cx_root_abs, "bin")
    cur_path = env.get("PATH", "")
    if not cur_path:
        env["PATH"] = cx_bin
    elif not cur_path.startswith(cx_bin + ":") and cur_path != cx_bin:
        env["PATH"] = f"{cx_bin}:{cur_path}"

    bottle_name = os.path.basename(bottle_dir_abs) or BOTTLE_NAME
    env.update(
        {
            "CX_INITIALIZED": f"{os.geteuid()}:{bottle_name}",
            "CX_ROOT": cx_root_abs,
            "CX_HOME": cx_home_abs,
            "CX_BOTTLE": bottle_name,
            "CX_BOTTLE_PATH": cx_bottle_path_abs,
            "CX_MANAGED_BOTTLE_PATH": cx_managed_bottle_path,
            "WINEPREFIX": bottle_dir_abs,
            "CX_GRAPHICS_BACKEND": "d3dmetal",
            "WINEMSYNC": "1",
            "WINEDEBUG": "-all",
            "CX_DEBUGMSG": "-all",
            "DOTNET_EnableWriteXorExecute": "0",
            "WINELOADER": wineloader,
            "CX_WINELOADER": wineloader,
            "WINESERVER": wineserver,
            "WINEDLLPATH": winedllpath,
            "WINEWRAPPER": winewrapper,
            "GST_PLUGIN_SYSTEM_PATH": gst_plugin_path,
            "GST_REGISTRY": gst_registry,
            "FEX_APP_CACHE_LOCATION": f"{bottle_dir_abs}/fex-emu/",
            "FEX_APP_CONFIG_LOCATION": f"{bottle_dir_abs}/fex-emu/",
            "FEX_APP_DATA_LOCATION": f"{bottle_dir_abs}/fex-emu/",
            "FEX_X87REDUCEDPRECISION": "1",
        }
    )
    if eff_arch != "arm64":
        env["ROSETTA_ADVERTISE_AVX"] = "1"

    for k, v in (mvk_env or {}).items():
        env[k] = v
    return env


# ---------- Safe Dylib Swapper & lsof Inode Verification ----------


def validate_candidate_dylib(dylib_path):
    """Validate candidate libMoltenVK.dylib is universal (x86_64 + arm64) and codesign-valid."""
    path = os.path.abspath(dylib_path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"candidate dylib not found: {path}")

    lipo_res = subprocess.run(["/usr/bin/lipo", "-archs", path], capture_output=True, text=True, timeout=10.0)
    if lipo_res.returncode != 0:
        raise RuntimeError(f"lipo -archs failed on {path}: {lipo_res.stderr.strip()}")
    archs = set((lipo_res.stdout or "").strip().split())
    if not {"x86_64", "arm64"}.issubset(archs):
        raise ValueError(f"candidate dylib {path} missing universal slices (got {sorted(archs)}, need x86_64+arm64)")

    cs_res = subprocess.run(["/usr/bin/codesign", "--verify", path], capture_output=True, text=True, timeout=10.0)
    if cs_res.returncode != 0:
        raise ValueError(f"codesign --verify failed on {path}: {cs_res.stderr.strip()}")

    return {"path": path, "archs": sorted(archs), "sha256": sha256_file(path)}


class DylibSwapManager:
    """Snapshots CrossOver libMoltenVK.dylib slices and restores them unconditionally."""

    def __init__(self, cx_root, backup_dir, keep_deployed=False):
        self.cx_root = os.path.abspath(cx_root)
        self.backup_dir = os.path.abspath(backup_dir)
        self.keep_deployed = bool(keep_deployed)
        self.targets = {}
        for slice_name, rel in (
            ("x86_64", os.path.join("lib", "x86_64", "libMoltenVK.dylib")),
            ("aarch64", os.path.join("lib", "aarch64", "libMoltenVK.dylib")),
        ):
            cand = os.path.join(self.cx_root, rel)
            if os.path.isfile(cand):
                self.targets[slice_name] = cand
        if not self.targets:
            legacy = os.path.join(self.cx_root, "lib64", "libMoltenVK.dylib")
            if os.path.isfile(legacy):
                self.targets["x86_64"] = legacy
        self.backups = {}
        self.orig_meta = {}
        self.swapped = False

    def snapshot(self):
        if not self.targets:
            raise FileNotFoundError(
                f"no CrossOver libMoltenVK.dylib found under {self.cx_root}/lib/{{x86_64,aarch64}} or lib64"
            )
        os.makedirs(self.backup_dir, exist_ok=True)
        for slice_name, dst in self.targets.items():
            if not os.path.isfile(dst):
                raise FileNotFoundError(f"CrossOver dylib slice not found: {dst}")
            bak = os.path.join(self.backup_dir, f"{slice_name}_libMoltenVK.dylib")
            st = os.stat(dst)
            orig_sha = sha256_file(dst)
            atomic_copy_file(dst, bak, mode=st.st_mode & 0o777)
            if sha256_file(bak) != orig_sha:
                raise RuntimeError(f"rollback backup sha256 mismatch for {dst}")
            self.backups[slice_name] = bak
            self.orig_meta[slice_name] = {
                "target": dst,
                "backup": bak,
                "orig_sha256": orig_sha,
                "orig_ino": st.st_ino,
                "mode": st.st_mode & 0o777,
            }
        atomic_write_text(
            os.path.join(self.backup_dir, "backup_manifest.json"),
            json.dumps(self.orig_meta, indent=2) + "\n",
        )
        return self.orig_meta

    def deploy(self, cand_dylib_path):
        info = validate_candidate_dylib(cand_dylib_path)
        if not self.backups:
            self.snapshot()
        deployed = {}
        self.swapped = True
        for slice_name, dst in self.targets.items():
            mode = self.orig_meta[slice_name]["mode"]
            atomic_copy_file(info["path"], dst, mode=mode)
            dst_sha = sha256_file(dst)
            if dst_sha != info["sha256"]:
                raise RuntimeError(f"deployed sha256 mismatch on {dst}: {dst_sha} != {info['sha256']}")
            cs_res = subprocess.run(["/usr/bin/codesign", "--verify", dst], capture_output=True, text=True, timeout=10.0)
            if cs_res.returncode != 0:
                raise RuntimeError(f"post-deploy codesign --verify failed on {dst}: {cs_res.stderr.strip()}")
            deployed[slice_name] = {
                "target": dst,
                "sha256": dst_sha,
                "ino": os.stat(dst).st_ino,
            }
        return deployed

    def restore(self):
        if not self.swapped or self.keep_deployed:
            return []
        restored = []
        errors = []
        for slice_name, dst in self.targets.items():
            bak = self.backups.get(slice_name)
            meta = self.orig_meta.get(slice_name, {})
            if not bak or not os.path.isfile(bak):
                errors.append(f"missing backup for {slice_name}: {bak}")
                continue
            try:
                atomic_copy_file(bak, dst, mode=meta.get("mode", 0o755))
                got_sha = sha256_file(dst)
                if got_sha != meta.get("orig_sha256"):
                    errors.append(f"restore sha mismatch for {dst}: {got_sha} != {meta.get('orig_sha256')}")
                else:
                    restored.append({"slice": slice_name, "target": dst, "sha256": got_sha})
            except Exception as exc:
                errors.append(f"restore failed for {dst}: {exc}")
        if errors:
            raise RuntimeError("; ".join(errors))
        self.swapped = False
        return restored


def parse_lsof_mapped_inodes(lsof_stdout):
    """Parse `/usr/sbin/lsof -p <pid>` rows -> list of (inode_int, path_str)."""
    rows = []
    for line in (lsof_stdout or "").splitlines():
        if not line.strip() or line.startswith("COMMAND "):
            continue
        parts = line.split(None, 8)
        if len(parts) < 9:
            continue
        node_tok, name = parts[7], parts[8]
        try:
            ino = int(node_tok)
        except ValueError:
            continue
        rows.append((ino, name))
    return rows


def _find_fex_or_rosetta_paths(rows):
    hits = []
    seen = set()
    for _ino, path in rows:
        low = path.lower()
        if any(tok in low for tok in ("libarm64ecfex", "libwow64fex", "rosetta", "/oah/")):
            if path not in seen:
                seen.add(path)
                hits.append(path)
    return hits


def verify_native_arm64_process(child_pid):
    """Run `/usr/sbin/lsof -p <child_pid>` and check no FEX/Rosetta libraries are mapped."""
    res = subprocess.run(
        ["/usr/sbin/lsof", "-p", str(int(child_pid))],
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    rows = parse_lsof_mapped_inodes(res.stdout or "")
    if not rows:
        return {"status": "not_ready", "fex_or_rosetta": []}
    return {"status": "verified", "fex_or_rosetta": _find_fex_or_rosetta_paths(rows)}


def verify_mapped_dylib_inode(child_pid, expected_path, expected_ino=None):
    """Run `/usr/sbin/lsof -p <child_pid>` and check libMoltenVK.dylib mapped inode."""
    if expected_ino is None:
        expected_ino = os.stat(expected_path).st_ino
    exp_real = os.path.realpath(expected_path)
    res = subprocess.run(
        ["/usr/sbin/lsof", "-p", str(int(child_pid))],
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    rows = parse_lsof_mapped_inodes(res.stdout or "")
    matched_paths = []
    for ino, path in rows:
        if "libMoltenVK.dylib" in path:
            matched_paths.append((ino, path))
    fex_or_rosetta = _find_fex_or_rosetta_paths(rows)
    if not matched_paths:
        return {
            "status": "not_yet_mapped",
            "expected_ino": expected_ino,
            "mapped": [],
            "fex_or_rosetta": fex_or_rosetta,
        }
    for ino, path in matched_paths:
        if os.path.realpath(path) == exp_real or path == expected_path:
            if ino == expected_ino:
                return {
                    "status": "verified",
                    "expected_ino": expected_ino,
                    "mapped_ino": ino,
                    "path": path,
                    "fex_or_rosetta": fex_or_rosetta,
                }
            return {
                "status": "inode_mismatch",
                "expected_ino": expected_ino,
                "mapped_ino": ino,
                "path": path,
                "fex_or_rosetta": fex_or_rosetta,
            }
    return {
        "status": "wrong_path",
        "expected_ino": expected_ino,
        "expected_path": expected_path,
        "mapped": matched_paths,
        "fex_or_rosetta": fex_or_rosetta,
    }


# ---------- Process Discovery, Progress, & Timeout ----------


def parse_ps_rows(ps_stdout):
    rows = []
    for line in (ps_stdout or "").splitlines():
        s = line.strip()
        if not s or s.startswith("PID "):
            continue
        parts = s.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            pgid = int(parts[2])
        except ValueError:
            continue
        rows.append((pid, ppid, pgid, parts[3]))
    return rows


_RUN_FLAG_RE = re.compile(r"(?:^|\s)--run(?:\s|$)")
_WAIT_CHILDREN_FLAG_RE = re.compile(r"(?:^|\s)--wait-children(?:\s|$)")
_STEAM_CLIENT_EXES = ("steamwebhelper.exe", "steamservice.exe", "gameoverlayui.exe", "steam.exe")
_WORKLOAD_EXES = ("3dmarksolarbayextreme.exe", "3dmarksteelnomad.exe")
_THREEDMARK_APP_EXES = (
    "3dmarksolarbayextreme.exe",
    "3dmarksteelnomad.exe",
    "3dmark.exe",
    "3dmarkcefprocess.exe",
    "3dmarkcmd.exe",
)
_PERSISTENT_UI_EXES = ("3dmark.exe", "steam.exe", "steamwebhelper.exe")


def _is_workload_exe_row(cmd_lower):
    if not any(tok in cmd_lower for tok in _WORKLOAD_EXES):
        return False
    # Never split on spaces because CrossOver paths may contain spaces.
    if (
        "winewrapper.exe" in cmd_lower
        or _RUN_FLAG_RE.search(cmd_lower)
        or _WAIT_CHILDREN_FLAG_RE.search(cmd_lower)
    ):
        return False
    return True


def find_matching_workload_pids(ps_stdout):
    """Return set of PIDs matching a 3DMark workload exe (excluding winewrapper)."""
    pids = set()
    for pid, _ppid, _row_pgid, cmd in parse_ps_rows(ps_stdout):
        if _is_workload_exe_row(cmd.lower()):
            pids.add(pid)
    return pids


def find_workload_child_pid(ps_stdout, pgid=None, unique_in_tag=None, exclude_pids=None):
    """Find spawned 3DMark workload exe PID (handles Wine double-fork setsid() PGID split)."""
    excluded = set(exclude_pids or ())
    tag_low = unique_in_tag.lower() if unique_in_tag else None
    fresh = []
    fallback = []
    for pid, _ppid, row_pgid, cmd in parse_ps_rows(ps_stdout):
        low = cmd.lower()
        if not _is_workload_exe_row(low):
            continue
        if tag_low is not None:
            if tag_low not in low:
                continue
        elif pgid is not None and row_pgid != pgid:
            continue
        if pid in excluded:
            fallback.append((pid, row_pgid))
        else:
            fresh.append((pid, row_pgid))
    if fresh:
        if pgid is not None:
            for pid, row_pgid in fresh:
                if row_pgid == pgid:
                    return pid
        return fresh[0][0]
    if tag_low is not None and fallback:
        return fallback[0][0]
    return None


def find_leg_survivor_pids(ps_stdout, unique_in_tag=None, extra_pids=None):
    """Find any live PIDs tagged with unique_in_tag plus explicit child PIDs."""
    self_pid = os.getpid()
    pids = set()
    for p in extra_pids or ():
        if isinstance(p, int) and p > 1 and p != self_pid:
            pids.add(p)
    if unique_in_tag:
        tag_low = unique_in_tag.lower()
        for pid, _ppid, _row_pgid, cmd in parse_ps_rows(ps_stdout):
            if pid > 1 and pid != self_pid and tag_low in cmd.lower():
                pids.add(pid)
    return sorted(pids)


def find_pgid_pids(ps_stdout, pgid):
    return [pid for pid, _ppid, row_pgid, _cmd in parse_ps_rows(ps_stdout) if row_pgid == pgid]


def query_ps_rows_live():
    try:
        res = subprocess.run(["/bin/ps", "-Ao", "pid=,ppid=,pgid=,command="], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            return res.stdout or ""
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def _killpg_safe(pgid, sig):
    if not pgid or pgid <= 1 or pgid == os.getpgrp():
        return False
    try:
        os.killpg(pgid, sig)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _kill_pid_safe(pid, sig):
    if not pid or pid <= 1 or pid == os.getpid():
        return False
    try:
        os.kill(pid, sig)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _getpgid_safe(pid):
    if not pid or pid <= 1:
        return None
    try:
        return os.getpgid(pid)
    except (ProcessLookupError, PermissionError, OSError):
        return None


def kill_process_tree_graceful(proc, pgid, extra_pids=None, ps_finder=None, grace_sec=5.0):
    """Send SIGTERM -> wait -> SIGKILL to launcher PGID plus any setsid() child PIDs/PGIDs."""
    self_pid = os.getpid()
    self_pgid = os.getpgrp()
    seen_pids = set()
    seen_pgids = set()
    if pgid and pgid > 1 and pgid != self_pgid:
        seen_pgids.add(pgid)

    def _refresh_targets():
        cands = list(extra_pids or ())
        if ps_finder is not None:
            try:
                cands.extend(ps_finder() or ())
            except Exception:
                pass
        for p in cands:
            if isinstance(p, int) and p > 1 and p != self_pid:
                seen_pids.add(p)
                p_pgid = _getpgid_safe(p)
                if p_pgid and p_pgid > 1 and p_pgid != self_pgid and p_pgid == p:
                    seen_pgids.add(p_pgid)

    def _signal_all(sig):
        for g in sorted(seen_pgids):
            _killpg_safe(g, sig)
        for p in sorted(seen_pids):
            _kill_pid_safe(p, sig)

    def _any_alive():
        if proc is not None and proc.poll() is None:
            return True
        for g in seen_pgids:
            if _killpg_safe(g, 0):
                return True
        for p in seen_pids:
            if _kill_pid_safe(p, 0):
                return True
        return False

    _refresh_targets()
    _signal_all(signal.SIGTERM)
    deadline = time.monotonic() + max(0.0, grace_sec)
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        step = min(remaining, 0.05)
        if proc is not None and proc.poll() is None:
            try:
                proc.wait(timeout=step)
            except subprocess.TimeoutExpired:
                pass
        else:
            time.sleep(step)
        if not _any_alive():
            return
    _refresh_targets()
    _signal_all(signal.SIGKILL)
    if proc is not None:
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass


def find_wineserver_binary(cx_root, bottle_dir=None, arch=None):
    bin_dir = os.path.join(os.path.abspath(cx_root), "bin")
    eff_arch = arch
    if eff_arch is None and bottle_dir is not None:
        eff_arch = detect_bottle_arch(bottle_dir)
    if eff_arch == "arm64":
        candidates = ("wineserver-arm64", "wineserver", "wineserver64", "wineserver-x86")
    else:
        candidates = ("wineserver-x86", "wineserver", "wineserver64", "wineserver-arm64")
    for name in candidates:
        cand = os.path.join(bin_dir, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def compute_wine_server_tag(bottle_dir):
    if not bottle_dir or not os.path.exists(bottle_dir):
        return None
    st = os.stat(bottle_dir)
    return f"server-{st.st_dev:x}-{st.st_ino:x}"


def parse_lsof_fpn_map(lsof_stdout):
    """Parse `lsof -F pn` output into {pid: [paths]}."""
    result = {}
    cur_pid = None
    for raw_line in (lsof_stdout or "").splitlines():
        if not raw_line:
            continue
        tag, val = raw_line[0], raw_line[1:]
        if tag == "p":
            try:
                cur_pid = int(val)
            except ValueError:
                cur_pid = None
        elif tag == "n" and cur_pid is not None:
            result.setdefault(cur_pid, []).append(val)
    return result


def query_mapped_cx_dylib_pids(cx_root):
    cx_abs = os.path.abspath(cx_root)
    targets = [
        p
        for p in (
            os.path.join(cx_abs, "lib", "x86_64", "libMoltenVK.dylib"),
            os.path.join(cx_abs, "lib", "aarch64", "libMoltenVK.dylib"),
            os.path.join(cx_abs, "lib64", "libMoltenVK.dylib"),
        )
        if os.path.exists(p)
    ]
    if not targets:
        return {}
    try:
        res = subprocess.run(
            ["/usr/sbin/lsof", "-F", "pn", "--", *targets],
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        return parse_lsof_fpn_map(res.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return {}


def query_wineserver_pids_for_bottle(ps_stdout, bottle_dir):
    server_tag = compute_wine_server_tag(bottle_dir)
    if not server_tag:
        return set()
    ws_cands = []
    for pid, _ppid, _pgid, cmd in parse_ps_rows(ps_stdout):
        if _is_wineserver_cmd(cmd.lower()):
            ws_cands.append(pid)
    if not ws_cands:
        return set()
    try:
        res = subprocess.run(
            ["/usr/sbin/lsof", "-a", "-p", ",".join(str(p) for p in ws_cands), "-d", "cwd", "-Fn"],
            capture_output=True,
            text=True,
            timeout=10.0,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    cwd_map = parse_lsof_fpn_map(res.stdout or "")
    matched = set()
    for pid, paths in cwd_map.items():
        for p in paths:
            if os.path.basename(p.rstrip("/")) == server_tag:
                matched.add(pid)
                break
    return matched


def query_ps_env_map(pids):
    pid_list = sorted({int(p) for p in (pids or ()) if isinstance(p, int) and p > 1})
    if not pid_list:
        return {}
    try:
        res = subprocess.run(
            ["/bin/ps", "-Eww", "-p", ",".join(str(p) for p in pid_list), "-o", "pid=,command="],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    env_map = {}
    for line in (res.stdout or "").splitlines():
        s = line.strip()
        if not s:
            continue
        parts = s.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        env_map[pid] = parts[1]
    return env_map


def parse_dirty_env_keys(env_text):
    dirty = []
    if not env_text:
        return dirty
    for key in SANITIZE_BOTTLE_KEYS:
        if re.search(rf"(?:^|\s){re.escape(key)}=", env_text):
            dirty.append(key)
    return dirty


def _is_wineserver_cmd(cmd_lower):
    head = cmd_lower.split(" -", 1)[0].strip()
    return os.path.basename(head).startswith("wineserver")


def _summarize_ps_cmd(cmd):
    s = cmd.strip().replace("\\", "/")
    if ".exe" in s.lower():
        m = re.search(r"([^/]+\.exe)\b", s, flags=re.IGNORECASE)
        if m:
            return m.group(1)
    return os.path.basename(s.split(" -", 1)[0]) or s[:40]


def classify_bottle_processes(
    ps_stdout,
    bottle_dir,
    wineserver_pids=None,
    mapped_dylib_pids=None,
    ps_env_by_pid=None,
):
    """Classify live bottle processes, wineservers, dirty env, and mapped libMoltenVK holders."""
    bottle_abs = os.path.abspath(bottle_dir)
    bottle_low = bottle_abs.lower()
    bottle_name_low = (os.path.basename(bottle_abs) or BOTTLE_NAME).lower()
    ws_set = set(wineserver_pids or ())
    dylib_map = dict(mapped_dylib_pids or {})
    env_map = dict(ps_env_by_pid or {})

    steam_pids = []
    app_pids = []
    workload_exe_pids = []
    persistent_ui_pids = []
    wineserver_list = []
    dirty_wineservers = []
    mapped_dylib_holders = []
    rows_by_pid = {}

    for pid, _ppid, _pgid, cmd in parse_ps_rows(ps_stdout):
        rows_by_pid[pid] = cmd
        low = cmd.lower()
        env_txt = env_map.get(pid, "")
        env_low = env_txt.lower()

        is_ws = pid in ws_set
        is_threedmark = any(tok in low for tok in _THREEDMARK_APP_EXES) or (
            "javaw.exe" in low and "3dmark" in low
        )
        is_steam = any(tok in low for tok in _STEAM_CLIENT_EXES)
        matches_bottle = (
            bottle_low in low
            or f"wineprefix={bottle_low}" in env_low
            or f"cx_bottle={bottle_name_low}" in env_low
            or f"cx_initialized={os.geteuid()}:{bottle_name_low}" in env_low
        )
        belongs = is_ws or is_threedmark or matches_bottle

        if pid in dylib_map:
            mapped_dylib_holders.append(
                {
                    "pid": pid,
                    "cmd": cmd,
                    "paths": list(dylib_map[pid]),
                    "belongs_to_bottle": belongs,
                    "is_workload_exe": _is_workload_exe_row(low),
                }
            )

        if not belongs:
            continue

        if is_ws:
            wineserver_list.append(pid)
            dirty_keys = parse_dirty_env_keys(env_txt)
            if dirty_keys:
                dirty_wineservers.append({"pid": pid, "cmd": cmd, "dirty_keys": dirty_keys})
            continue

        if _is_wineserver_cmd(low):
            continue

        if _is_workload_exe_row(low):
            workload_exe_pids.append(pid)
        if any(tok in low for tok in _PERSISTENT_UI_EXES):
            persistent_ui_pids.append(pid)

        if is_steam:
            steam_pids.append(pid)
        else:
            app_pids.append(pid)

    for pid, paths in sorted(dylib_map.items()):
        if pid not in rows_by_pid:
            mapped_dylib_holders.append(
                {
                    "pid": pid,
                    "cmd": "<unknown>",
                    "paths": list(paths),
                    "belongs_to_bottle": False,
                    "is_workload_exe": False,
                }
            )

    return {
        "bottle_dir": bottle_abs,
        "steam_pids": steam_pids,
        "app_pids": app_pids,
        "workload_exe_pids": workload_exe_pids,
        "persistent_ui_pids": persistent_ui_pids,
        "wineserver_pids": sorted(set(wineserver_list)),
        "dirty_wineservers": dirty_wineservers,
        "mapped_dylib_holders": mapped_dylib_holders,
        "rows_by_pid": rows_by_pid,
    }


def inspect_bottle_state(bottle_dir, cx_root):
    ps_stdout = query_ps_rows_live()
    mapped_dylib_pids = query_mapped_cx_dylib_pids(cx_root)
    ws_pids = query_wineserver_pids_for_bottle(ps_stdout, bottle_dir)

    inspect_env_pids = set(ws_pids) | set(mapped_dylib_pids.keys())
    for pid, _ppid, _pgid, cmd in parse_ps_rows(ps_stdout):
        low = cmd.lower()
        if (
            ":\\" in low
            or low.startswith("c:")
            or any(
                tok in low
                for tok in (
                    *_STEAM_CLIENT_EXES,
                    *_THREEDMARK_APP_EXES,
                    "winewrapper.exe",
                    "wine64-preloader",
                    "wine-preloader",
                    "aarch64-unix/wine",
                )
            )
        ):
            inspect_env_pids.add(pid)
    ps_env = query_ps_env_map(inspect_env_pids)
    return classify_bottle_processes(
        ps_stdout,
        bottle_dir=bottle_dir,
        wineserver_pids=ws_pids,
        mapped_dylib_pids=mapped_dylib_pids,
        ps_env_by_pid=ps_env,
    )


def assert_clean_bottle_preflight(state, require_clean_bottle=False, uses_dylib_swap=False, multi_api_or_abba=False):
    """Return error string if pre-flight clean bottle guard fails, else None."""
    if not (require_clean_bottle or uses_dylib_swap or multi_api_or_abba):
        return None
    reasons = []
    if state.get("mapped_dylib_holders"):
        desc = ", ".join(
            f"pid={h['pid']}({_summarize_ps_cmd(h['cmd'])})"
            for h in state["mapped_dylib_holders"]
        )
        reasons.append(f"process(es) map CrossOver libMoltenVK.dylib: {desc}")
    if state.get("dirty_wineservers"):
        desc = ", ".join(
            f"pid={w['pid']} keys={w['dirty_keys']}" for w in state["dirty_wineservers"]
        )
        reasons.append(f"3DMark wineserver has stale debug env: {desc}")
    clients = list(state.get("steam_pids") or []) + list(state.get("app_pids") or [])
    if clients:
        desc = ", ".join(str(p) for p in clients)
        reasons.append(f"3DMark bottle client process(es) running: pids=[{desc}]")
    if require_clean_bottle and state.get("wineserver_pids"):
        reasons.append(f"3DMark wineserver active: pids={state['wineserver_pids']}")
    if not reasons:
        return None
    return (
        "bottle pre-flight failed ("
        + "; ".join(reasons)
        + "); stop active 3DMark bottle processes cleanly with --stop-bottle before running"
    )


def stop_bottle_processes(
    bottle_dir,
    cx_root,
    grace_sec=5.0,
):
    """Safely stop 3DMark bottle in Docs/tools/stop_game.sh order: Steam -> 3DMark/Wine -> wait -> survivors -> wineserver -k."""
    wineserver_bin = find_wineserver_binary(cx_root, bottle_dir=bottle_dir)
    actions = []

    def _poll_until_gone(get_pids_fn, timeout_s):
        dl = time.monotonic() + max(0.0, float(timeout_s))
        while True:
            st = inspect_bottle_state(bottle_dir, cx_root)
            rem = list(get_pids_fn(st))
            if not rem or time.monotonic() >= dl:
                return st, rem
            time.sleep(0.2)

    state = inspect_bottle_state(bottle_dir, cx_root)
    if state["steam_pids"]:
        for p in state["steam_pids"]:
            _kill_pid_safe(p, signal.SIGTERM)
            actions.append(("SIGTERM_STEAM", p))
        state, _ = _poll_until_gone(lambda s: s["steam_pids"], grace_sec)

    if state["app_pids"]:
        for p in state["app_pids"]:
            _kill_pid_safe(p, signal.SIGTERM)
            actions.append(("SIGTERM_APP", p))
        state, _ = _poll_until_gone(lambda s: s["app_pids"] + s["steam_pids"], grace_sec)

    if state["wineserver_pids"]:
        state, _ = _poll_until_gone(lambda s: s["wineserver_pids"], grace_sec)

    survivors = list(state["steam_pids"]) + list(state["app_pids"])
    if survivors:
        for p in survivors:
            _kill_pid_safe(p, signal.SIGKILL)
            actions.append(("SIGKILL_CLIENT", p))
        state, survivors = _poll_until_gone(lambda s: s["steam_pids"] + s["app_pids"], 2.0)

    if not survivors and state["wineserver_pids"] and wineserver_bin:
        ws_env = {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "WINEPREFIX": os.path.abspath(bottle_dir),
            "CX_ROOT": os.path.abspath(cx_root),
        }
        try:
            subprocess.run([wineserver_bin, "-k"], env=ws_env, capture_output=True, text=True, timeout=10.0)
            actions.append(("WINESERVER_K", wineserver_bin))
        except (OSError, subprocess.SubprocessError) as exc:
            actions.append(("WINESERVER_K_ERR", str(exc)))
        state, _ = _poll_until_gone(lambda s: s["wineserver_pids"], 3.0)

    remaining_bottle = (
        list(state["steam_pids"])
        + list(state["app_pids"])
        + list(state["wineserver_pids"])
        + [h["pid"] for h in state["mapped_dylib_holders"] if h.get("belongs_to_bottle")]
    )
    return {
        "stopped_cleanly": len(remaining_bottle) == 0,
        "actions": actions,
        "state": state,
    }


def drain_leg_between_runs(
    bottle_dir,
    cx_root,
    child_pid=None,
    wineserver_wait_timeout_s=15.0,
    arch=None,
):
    """Wait for child exit, drain wineserver -w when no persistent UI is running, and verify zero lingering lsof maps."""
    if isinstance(child_pid, int) and child_pid > 1:
        dl = time.monotonic() + 5.0
        while _kill_pid_safe(child_pid, 0) and time.monotonic() < dl:
            time.sleep(0.1)

    state = inspect_bottle_state(bottle_dir, cx_root)
    ws_wait_status = "skipped_persistent_ui"
    wineserver_bin = find_wineserver_binary(cx_root, bottle_dir=bottle_dir, arch=arch)
    if not state["persistent_ui_pids"]:
        if wineserver_bin and state["wineserver_pids"]:
            ws_env = {
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "WINEPREFIX": os.path.abspath(bottle_dir),
                "CX_ROOT": os.path.abspath(cx_root),
            }
            try:
                res = subprocess.run(
                    [wineserver_bin, "-w"],
                    env=ws_env,
                    capture_output=True,
                    text=True,
                    timeout=min(15.0, float(wineserver_wait_timeout_s)),
                )
                ws_wait_status = f"rc={res.returncode}"
            except subprocess.TimeoutExpired:
                ws_wait_status = "timeout_15s"
            except (OSError, subprocess.SubprocessError) as exc:
                ws_wait_status = f"err:{exc}"
        else:
            ws_wait_status = "skipped_no_wineserver"

    dl_lsof = time.monotonic() + 3.0
    lingering_wl = []
    while True:
        state = inspect_bottle_state(bottle_dir, cx_root)
        lingering_wl = [
            h for h in state["mapped_dylib_holders"] if h.get("is_workload_exe")
        ]
        if not lingering_wl or time.monotonic() >= dl_lsof:
            break
        time.sleep(0.1)

    if lingering_wl:
        pids_str = ", ".join(str(h["pid"]) for h in lingering_wl)
        raise RuntimeError(
            f"lingering 3DMark workload exe still maps libMoltenVK.dylib after leg teardown: pids=[{pids_str}]"
        )
    return {
        "wineserver_wait": ws_wait_status,
        "lingering_workload_exe": list(state["workload_exe_pids"]),
        "mapped_dylib_holders": list(state["mapped_dylib_holders"]),
    }


def parse_progress_state(out_json_path, stdout_path):
    """Best-effort parse of workload progressPercentage and lifecycle events."""
    pct = None
    workload_started = False
    workload_completed = False
    latest_event = None

    if out_json_path and os.path.isfile(out_json_path):
        try:
            with open(out_json_path, "r", encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
        except OSError:
            raw = ""
        if raw.strip():
            try:
                doc = json.loads(raw)
                if isinstance(doc, dict):
                    if isinstance(doc.get("progressPercentage"), (int, float)):
                        pct = float(doc["progressPercentage"])
                    for ev in doc.get("events") or []:
                        if not isinstance(ev, dict):
                            continue
                        etype = str(ev.get("eventType") or "")
                        latest_event = etype or latest_event
                        if etype in ("WORKLOAD_STARTED", "WORKLOAD_RUNNING", "SECTION0_STARTED", "SECTION1_STARTED", "SECTION2_STARTED"):
                            workload_started = True
                        elif etype == "WORKLOAD_COMPLETED":
                            workload_completed = True
                        if isinstance(ev.get("progressPercentage"), (int, float)):
                            if not etype.startswith("INITIALIZATION_"):
                                pct = float(ev["progressPercentage"])
            except ValueError:
                matches = _PROGRESS_PCT_RE.findall(raw)
                if matches:
                    pct = float(matches[-1])
                if "WORKLOAD_STARTED" in raw or "WORKLOAD_RUNNING" in raw:
                    workload_started = True
                if "WORKLOAD_COMPLETED" in raw:
                    workload_completed = True

    if stdout_path and os.path.isfile(stdout_path):
        try:
            with open(stdout_path, "r", encoding="utf-8", errors="replace") as fh:
                stxt = fh.read()
        except OSError:
            stxt = ""
        if stxt:
            if "WORKLOAD_STARTED" in stxt or "WORKLOAD_RUNNING" in stxt or "SECTION0_STARTED" in stxt:
                workload_started = True
            if "WORKLOAD_COMPLETED" in stxt:
                workload_completed = True
            matches = _PROGRESS_PCT_RE.findall(stxt)
            if matches:
                pct = float(matches[-1])

    return {
        "progress_pct": pct,
        "workload_started": workload_started,
        "workload_completed": workload_completed,
        "latest_event": latest_event,
    }


def list_exported_frames(frame_dir):
    if not os.path.isdir(frame_dir):
        return []
    files = []
    for name in sorted(os.listdir(frame_dir)):
        if name.lower().endswith(".png"):
            p = os.path.join(frame_dir, name)
            if os.path.isfile(p):
                files.append(p)
    return files


# ---------- Output JSON Parser & ABBA Stats ----------


def _parse_boolish(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        low = val.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return None


def parse_3dmark_output(
    out_json_path,
    mode="perf",
    allow_windowed=False,
    require_timeseries=True,
    workload="solarbay",
    preset=None,
):
    """Parse 3DMark workload --out JSON and compute score, percentiles, and optional shot stats."""
    if workload not in WORKLOADS:
        raise ValueError(f"unknown workload: {workload}")
    wl = WORKLOADS[workload]
    eff_preset = preset or wl["default_preset"]
    if eff_preset not in wl["presets"]:
        raise ValueError(f"unknown preset {eff_preset!r} for workload {workload!r}")
    p_spec = wl["presets"][eff_preset]
    score_scale = float(p_spec["score_scale"])
    result_prefixes = wl["result_type_prefixes"]
    shot_cuts = p_spec["shot_cuts_sec"]
    expected_swapchain = p_spec.get("expected_swapchain")

    with open(out_json_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    status_obj = data.get("status") or {}
    status_code = status_obj.get("statusCode")
    if status_code != "SUCCESS":
        detail = status_obj.get("detailedMessage") or ""
        raise ValueError(f"workload statusCode={status_code!r} != 'SUCCESS' ({detail})")

    ws_sec = None
    for ev in data.get("events") or []:
        if isinstance(ev, dict) and ev.get("eventType") == "WORKLOAD_STARTED":
            ms = ev.get("msSinceStart")
            if isinstance(ms, (int, float)) and math.isfinite(ms):
                ws_sec = float(ms) / 1000.0
                break

    outputs = data.get("outputs") or []
    mean_fps = None
    result_type = None
    times = []
    fps_vals = []
    windowed_flag = False
    display_mode = None

    for item in outputs:
        if not isinstance(item, dict):
            continue
        otype = item.get("outputType")
        if otype == "TYPED_RESULT":
            rtype = str(item.get("resultType") or "")
            if any(rtype.startswith(pfx) for pfx in result_prefixes):
                val = item.get("value")
                if isinstance(val, dict):
                    cand = val.get("mean_fps", val.get("value"))
                else:
                    cand = val if val is not None else item.get("mean_fps")
                if cand is not None:
                    mean_fps = float(cand)
                    result_type = rtype
        elif otype == "TIME_SERIES" and item.get("outputName") == "fps":
            times = [float(x) for x in (item.get("times") or [])]
            fps_vals = [float(x) for x in (item.get("values") or [])]
        elif otype == "WINDOWED_MODE":
            raw_w = item.get("windowed") if "windowed" in item else item.get("windowedMode")
            parsed_w = _parse_boolish(raw_w)
            if parsed_w is True:
                windowed_flag = True
        elif otype == "DISPLAY_MODE":
            display_mode = item

    if windowed_flag and mode == "perf" and not allow_windowed:
        raise ValueError("WINDOWED_MODE.windowed is true in perf mode")

    if mean_fps is None or not math.isfinite(mean_fps):
        if require_timeseries:
            pfx_desc = "/".join(result_prefixes)
            raise ValueError(f"missing TYPED_RESULT ({pfx_desc}*) mean_fps in workload output")
        score = None
    else:
        score = int(math.floor(score_scale * max(0.00001, float(mean_fps))))

    valid_fps = [v for v in fps_vals if math.isfinite(v) and v > 0.0]
    if not valid_fps:
        if require_timeseries:
            raise ValueError("missing positive TIME_SERIES 'fps' values in workload output")
        return {
            "status_code": status_code,
            "result_type": result_type,
            "mean_fps": float(mean_fps) if mean_fps is not None and math.isfinite(mean_fps) else None,
            "score": score,
            "samples": 0,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "min_fps": None,
            "max_fps": None,
            "windowed": windowed_flag,
            "display_mode": display_mode,
            "shots": [],
        }

    ms_sorted = sorted(1000.0 / v for v in valid_fps)
    p50_ms = percentile_sorted(ms_sorted, 50.0)
    p95_ms = percentile_sorted(ms_sorted, 95.0)
    p99_ms = percentile_sorted(ms_sorted, 99.0)
    min_fps = min(valid_fps)
    max_fps = max(valid_fps)

    shots = []
    if shot_cuts:
        paired = [
            (t, v)
            for t, v in zip(times, fps_vals)
            if math.isfinite(t) and math.isfinite(v) and v > 0.0
        ]
        if (
            paired
            and ws_sec is not None
            and ws_sec > 0.5
            and paired[0][0] >= max(0.5, ws_sec - 1.0)
            and paired[0][0] > 0.5 * ws_sec
        ):
            paired = [(max(0.0, t - ws_sec), v) for t, v in paired]
        n_shots = len(shot_cuts) - 1
        for i in range(n_shots):
            t0 = shot_cuts[i]
            t1 = shot_cuts[i + 1]
            if i < n_shots - 1:
                seg_vals = [v for t, v in paired if t0 <= t < t1]
            else:
                seg_vals = [v for t, v in paired if t >= t0]
            if seg_vals:
                seg_ms = sorted(1000.0 / v for v in seg_vals)
                shot_mean_fps = sum(seg_vals) / len(seg_vals)
                shots.append(
                    {
                        "shot": i + 1,
                        "t_start_s": t0,
                        "t_end_s": t1,
                        "samples": len(seg_vals),
                        "mean_fps": shot_mean_fps,
                        "min_fps": min(seg_vals),
                        "max_fps": max(seg_vals),
                        "p50_ms": percentile_sorted(seg_ms, 50.0),
                        "p95_ms": percentile_sorted(seg_ms, 95.0),
                        "p99_ms": percentile_sorted(seg_ms, 99.0),
                    }
                )
            else:
                shots.append(
                    {
                        "shot": i + 1,
                        "t_start_s": t0,
                        "t_end_s": t1,
                        "samples": 0,
                        "mean_fps": None,
                        "min_fps": None,
                        "max_fps": None,
                        "p50_ms": None,
                        "p95_ms": None,
                        "p99_ms": None,
                    }
                )

    if display_mode and mode == "perf" and expected_swapchain is not None:
        res = display_mode.get("swapchainResolution")
        if isinstance(res, list) and len(res) >= 2 and [int(res[0]), int(res[1])] != list(expected_swapchain):
            print(
                f"WARN [3dmark] DISPLAY_MODE.swapchainResolution={res} != {list(expected_swapchain)}",
                file=sys.stderr,
                flush=True,
            )

    return {
        "status_code": status_code,
        "result_type": result_type,
        "mean_fps": float(mean_fps),
        "score": score,
        "samples": len(valid_fps),
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "p99_ms": p99_ms,
        "min_fps": min_fps,
        "max_fps": max_fps,
        "windowed": windowed_flag,
        "display_mode": display_mode,
        "shots": shots,
    }


def _wilcoxon_signed_rank_cdf(k):
    max_s = k * (k + 1) // 2
    dp = [0] * (max_s + 1)
    dp[0] = 1
    for rank in range(1, k + 1):
        nxt = dp[:]
        for s in range(max_s - rank + 1):
            if dp[s]:
                nxt[s + rank] += dp[s]
        dp = nxt
    return dp


def _wilcoxon_ci_indices(k, alpha=0.05):
    n_walsh = k * (k + 1) // 2
    if k < 6:
        return 0, n_walsh - 1
    dp = _wilcoxon_signed_rank_cdf(k)
    total = 1 << k
    half_alpha = alpha / 2.0
    cum = 0
    lo_rank = 0
    for s, cnt in enumerate(dp):
        cum += cnt
        if (cum / total) <= half_alpha:
            lo_rank = s + 1
        else:
            break
    lo_idx = max(0, lo_rank - 1)
    hi_idx = min(n_walsh - 1, n_walsh - 1 - lo_idx)
    return lo_idx, hi_idx


def _summarize_metric_abba(blocks, getter, higher_is_better=True):
    """Compute per-block ABBA geometric ratios B/A, geomean, HL median, and Wilcoxon CI (K>=6)."""
    ratios = []
    a_vals = []
    b_vals = []
    for a1, b1, b2, a2 in blocks:
        va1, vb1, vb2, va2 = getter(a1), getter(b1), getter(b2), getter(a2)
        if any(v is None or not math.isfinite(v) or v <= 0.0 for v in (va1, vb1, vb2, va2)):
            return None
        ratios.append(math.sqrt((vb1 * vb2) / (va1 * va2)))
        a_vals.extend((va1, va2))
        b_vals.extend((vb1, vb2))

    if not ratios:
        return None
    log_r = [math.log(r) for r in ratios]
    geomean = math.exp(sum(log_r) / len(log_r))
    k = len(log_r)
    walsh = sorted(0.5 * (log_r[i] + log_r[j]) for i in range(k) for j in range(i, k))
    mid = len(walsh) // 2
    hl_log = walsh[mid] if len(walsh) % 2 == 1 else 0.5 * (walsh[mid - 1] + walsh[mid])
    hl_ratio = math.exp(hl_log)
    out = {
        "blocks": k,
        "a_mean": sum(a_vals) / len(a_vals),
        "b_mean": sum(b_vals) / len(b_vals),
        "block_ratios_b_over_a": ratios,
        "geomean_ratio_b_over_a": geomean,
        "hl_ratio_b_over_a": hl_ratio,
        "delta_pct_b_vs_a": (geomean - 1.0) * 100.0,
        "higher_is_better": higher_is_better,
    }
    if k >= 6:
        lo_i, hi_i = _wilcoxon_ci_indices(k)
        out["ci95_low"] = math.exp(walsh[lo_i])
        out["ci95_high"] = math.exp(walsh[hi_i])
    return out


def compute_abba_summary(blocks, arm_a_label, arm_b_label):
    """Aggregate ABBA block metrics (score, mean_fps, p50/p95/p99 ms, and per-shot means)."""
    summary = {
        "arm_a": arm_a_label,
        "arm_b": arm_b_label,
        "blocks": len(blocks),
        "metrics": {},
        "shots": [],
    }
    metric_specs = (
        ("score", lambda m: float(m["score"]), True),
        ("mean_fps", lambda m: float(m["mean_fps"]), True),
        ("p50_ms", lambda m: float(m["p50_ms"]), False),
        ("p95_ms", lambda m: float(m["p95_ms"]), False),
        ("p99_ms", lambda m: float(m["p99_ms"]), False),
    )
    for name, getter, hib in metric_specs:
        res = _summarize_metric_abba(blocks, getter, higher_is_better=hib)
        if res is not None:
            summary["metrics"][name] = res

    first_shots = (blocks[0][0].get("shots") or []) if blocks else []
    for shot_idx in range(len(first_shots)):
        res = _summarize_metric_abba(
            blocks,
            lambda m, idx=shot_idx: (m.get("shots") or [])[idx].get("mean_fps")
            if idx < len(m.get("shots") or [])
            else None,
            higher_is_better=True,
        )
        if res is not None:
            res["shot"] = shot_idx + 1
            res["t_start_s"] = first_shots[shot_idx].get("t_start_s")
            res["t_end_s"] = first_shots[shot_idx].get("t_end_s")
            summary["shots"].append(res)
    return summary


# ---------- Single-Leg Execution ----------


def validate_workload_app_local_dlls(exe_unix_dir, exe_name, eff_arch, api):
    """Validate app-local d3dcompiler_47.dll (arm64) and dxgi.dll (required on dx12; arch-checked whenever present)."""
    allowed_mach = _ARM64_PE_MACHINES if eff_arch == "arm64" else _X64_PE_MACHINES
    if eff_arch == "arm64":
        d3dc_path = os.path.join(exe_unix_dir, "d3dcompiler_47.dll")
        d3dc_mach = read_pe_machine(d3dc_path)
        if d3dc_mach not in _ARM64_PE_MACHINES:
            raise RuntimeError(
                f"ARM64 run requires app-local ARM64/ARM64X d3dcompiler_47.dll next to {exe_name}; "
                f"got machine={hex(d3dc_mach) if d3dc_mach is not None else 'MISSING'} at {d3dc_path}"
            )
    dxgi_shim_path = os.path.join(exe_unix_dir, "dxgi.dll")
    dxgi_exists = os.path.isfile(dxgi_shim_path)
    if api == "dx12" and not dxgi_exists:
        raise RuntimeError(
            "DX12 arm requires app-local dxgi.dll (games/3dmark/shims/dxgi_warpshim/build.sh "
            f"--arch {eff_arch}) next to {exe_name}; missing {dxgi_shim_path}"
        )
    if dxgi_exists:
        dxgi_mach = read_pe_machine(dxgi_shim_path)
        if dxgi_mach not in allowed_mach:
            raise RuntimeError(
                f"app-local dxgi.dll machine mismatch for arch={eff_arch} api={api} "
                f"(got {hex(dxgi_mach) if dxgi_mach is not None else 'invalid'} at {dxgi_shim_path}); "
                f"rebuild with games/3dmark/shims/dxgi_warpshim/build.sh --arch {eff_arch}"
            )
    return sha256_file(dxgi_shim_path) if dxgi_exists else None


def _resolve_expected_dylib(cx_root, target_slice):
    primary = os.path.join(os.path.abspath(cx_root), "lib", target_slice, "libMoltenVK.dylib")
    if os.path.isfile(primary):
        return primary
    if target_slice == "x86_64":
        legacy = os.path.join(os.path.abspath(cx_root), "lib64", "libMoltenVK.dylib")
        if os.path.isfile(legacy):
            return legacy
    return primary


def run_single_leg(
    leg_spec,
    args,
    leg_dir,
    bottle_dir,
    cx_root,
    cx_home=DEFAULT_CX_HOME,
    cx_bottle_path=None,
    cx_managed_bottle_path=DEFAULT_CX_MANAGED_BOTTLE_PATH,
    swap_mgr=None,
    frames_dest_fn=None,
):
    """Execute one 3DMark workload leg with hard process-group timeout."""
    os.makedirs(leg_dir, exist_ok=True)
    uid = f"{os.getpid()}_{uuid.uuid4().hex[:8]}"
    api = leg_spec["api"]
    arm_label = leg_spec["arm_label"]
    warmup = bool(leg_spec.get("warmup", False))
    dylib_path = leg_spec.get("dylib")

    workload_key = args.workload
    wl = WORKLOADS[workload_key]
    eff_arch = resolve_bottle_arch(args.arch, bottle_dir)
    arch_dir = "arm64" if eff_arch == "arm64" else "x64"
    win_workdir = wl["win_workdir"]
    win_exe = f"{win_workdir}\\windows\\bin\\{arch_dir}\\{wl['exe_name']}"
    tmp_prefix = wl["tmp_prefix"]

    win_tmp_unix = win_to_unix_path(bottle_dir, WIN_TMP_DIR)
    exe_unix_dir = os.path.join(win_to_unix_path(bottle_dir, win_workdir), "windows", "bin", arch_dir)
    target_slice = "aarch64" if eff_arch == "arm64" else "x86_64"
    expected_dylib = _resolve_expected_dylib(cx_root, target_slice)
    expected_ino = None
    t_start_wall = time.time()

    leg_record = {
        "arm": arm_label,
        "workload": workload_key,
        "arch": eff_arch,
        "win_exe": win_exe,
        "api": api,
        "warmup": warmup,
        "mode": args.mode,
        "preset": args.preset,
        "rt_mode": args.rt_mode if wl["uses_rt_mode"] else None,
        "dylib": os.path.abspath(dylib_path) if dylib_path else None,
        "deployed_info": None,
        "expected_dylib_ino": None,
        "dxgi_warpshim_sha256": None,
        "thermal_start": read_thermal_state(),
        "power_start": read_power_info(),
        "display_start": read_display_info(),
        "effective_mvk_env": {},
        "child_pid": None,
        "lsof_inode_check": None,
        "arm64_lsof_check": None,
        "native_arm64_verified": None,
        "screenshot_path": None,
        "screenshot_error": None,
        "frames": [],
        "returncode": None,
        "status": "unknown",
        "metrics": None,
        "error": None,
    }

    try:
        dxgi_shim_sha = validate_workload_app_local_dlls(exe_unix_dir, wl["exe_name"], eff_arch, api)
    except Exception as exc:
        leg_record["status"] = "FAIL"
        leg_record["returncode"] = 1
        leg_record["error"] = str(exc)
        leg_record["wall_sec"] = round(time.time() - t_start_wall, 3)
        leg_record["thermal_end"] = read_thermal_state()
        return leg_record
    leg_record["dxgi_warpshim_sha256"] = dxgi_shim_sha

    os.makedirs(win_tmp_unix, exist_ok=True)

    win_in = f"{WIN_TMP_DIR}\\{tmp_prefix}_{uid}_in.json"
    win_out = f"{WIN_TMP_DIR}\\{tmp_prefix}_{uid}_out.json"
    unix_in = win_to_unix_path(bottle_dir, win_in)
    unix_out = win_to_unix_path(bottle_dir, win_out)

    win_frames_prefix = None
    unix_frames_dir = None
    if args.mode == "frames":
        win_frames_dir = f"{WIN_TMP_DIR}\\{tmp_prefix}_frames_{uid}"
        win_frames_prefix = f"{win_frames_dir}\\frame_"
        unix_frames_dir = win_to_unix_path(bottle_dir, win_frames_dir)
        os.makedirs(unix_frames_dir, exist_ok=True)

    payload = build_workload_payload(
        preset=args.preset,
        api=api,
        rt_mode=args.rt_mode,
        loop_frame=args.loop_frame,
        mode=args.mode,
        frame_range=args.parsed_frame_range,
        frame_stride=args.frame_stride,
        frame_out_prefix=win_frames_prefix,
        offscreen_mosaic=bool(args.offscreen_mosaic),
        workload=workload_key,
    )

    if os.path.exists(unix_out):
        os.unlink(unix_out)
    atomic_write_text(unix_in, json.dumps(payload, indent=2) + "\n")
    shutil.copy2(unix_in, os.path.join(leg_dir, "in.json"))

    mvk_overrides = parse_mvk_env_list(args.mvk_env)
    env = build_isolated_env(
        bottle_dir=bottle_dir,
        cx_root=cx_root,
        cx_home=cx_home,
        cx_bottle_path=cx_bottle_path,
        cx_managed_bottle_path=cx_managed_bottle_path,
        mvk_env=mvk_overrides,
        arch=eff_arch,
    )

    deployed_info = None
    if dylib_path and swap_mgr is not None:
        deployed_info = swap_mgr.deploy(dylib_path)
    if deployed_info is not None and target_slice in deployed_info:
        expected_ino = deployed_info[target_slice]["ino"]
    else:
        expected_ino = os.stat(expected_dylib).st_ino if os.path.isfile(expected_dylib) else None
    leg_record["expected_dylib_ino"] = expected_ino

    cmd_argv = [
        env["WINELOADER"],
        env["WINEWRAPPER"],
        "--workdir",
        win_workdir,
        "--no-convert",
        "--wait-children",
        "--run",
        "--",
        win_exe,
        "--in",
        win_in,
        "--out",
        win_out,
    ]

    stdout_path = os.path.join(leg_dir, "stdout.log")
    stderr_path = os.path.join(leg_dir, "stderr.log")

    t_start_mono = time.monotonic()
    deadline = t_start_mono + float(args.duration)

    leg_record["deployed_info"] = deployed_info
    leg_record["effective_mvk_env"] = {
        k: v for k, v in sorted(env.items()) if k.startswith("MVK_") or k.startswith("MTL_")
    }

    unique_in_tag = f"{tmp_prefix}_{uid}_in.json"
    pre_workload_pids = find_matching_workload_pids(query_ps_rows_live())

    proc = None
    pgid = None
    child_pid = None
    discovered_child_pid = None
    seen_child_pids = set()
    lsof_checked = False
    screenshot_taken = False
    workload_start_mono = None
    last_lsof_mono = 0.0
    timed_out = False

    def _kill_leg_tree(grace=5.0):
        kill_process_tree_graceful(
            proc,
            pgid,
            extra_pids=seen_child_pids,
            ps_finder=lambda: find_leg_survivor_pids(
                query_ps_rows_live(),
                unique_in_tag=unique_in_tag,
                extra_pids=seen_child_pids,
            ),
            grace_sec=grace,
        )

    try:
        out_fh = open(stdout_path, "wb")
        err_fh = open(stderr_path, "wb")
        try:
            proc = subprocess.Popen(
                cmd_argv,
                env=env,
                stdin=subprocess.PIPE,
                stdout=out_fh,
                stderr=err_fh,
                start_new_session=True,
            )
            pgid = proc.pid
        finally:
            out_fh.close()
            err_fh.close()

        while True:
            rc = proc.poll()
            now_mono = time.monotonic()

            if discovered_child_pid is None:
                ps_txt = query_ps_rows_live()
                cand_pid = find_workload_child_pid(
                    ps_txt,
                    pgid,
                    unique_in_tag=unique_in_tag,
                    exclude_pids=pre_workload_pids,
                )
                if cand_pid is not None:
                    discovered_child_pid = cand_pid
                    child_pid = cand_pid
                    seen_child_pids.add(cand_pid)
                    leg_record["child_pid"] = child_pid

            if (
                api == "vulkan"
                and child_pid is not None
                and not lsof_checked
                and expected_ino is not None
                and (now_mono - last_lsof_mono) >= 1.0
            ):
                last_lsof_mono = now_mono
                lsof_res = verify_mapped_dylib_inode(child_pid, expected_dylib, expected_ino)
                if lsof_res["status"] == "verified":
                    lsof_checked = True
                    leg_record["lsof_inode_check"] = lsof_res
                    if eff_arch == "arm64":
                        emul_hits = lsof_res.get("fex_or_rosetta") or []
                        leg_record["native_arm64_verified"] = (len(emul_hits) == 0)
                        if emul_hits:
                            _kill_leg_tree(grace=5.0)
                            raise RuntimeError(f"ARM64 Vulkan leg unexpectedly loaded emulator/Rosetta: {emul_hits}")
                elif lsof_res["status"] in ("inode_mismatch", "wrong_path"):
                    leg_record["lsof_inode_check"] = lsof_res
                    _kill_leg_tree(grace=5.0)
                    raise RuntimeError(f"live mapped dylib verification failed: {lsof_res}")
            elif (
                eff_arch == "arm64"
                and api == "dx12"
                and child_pid is not None
                and not lsof_checked
                and (now_mono - last_lsof_mono) >= 1.0
            ):
                last_lsof_mono = now_mono
                arm64_res = verify_native_arm64_process(child_pid)
                if arm64_res["status"] == "verified":
                    lsof_checked = True
                    leg_record["arm64_lsof_check"] = arm64_res
                    emul_hits = arm64_res.get("fex_or_rosetta") or []
                    leg_record["native_arm64_verified"] = (len(emul_hits) == 0)
                    if emul_hits:
                        _kill_leg_tree(grace=5.0)
                        raise RuntimeError(f"ARM64 DX12 leg unexpectedly loaded emulator/Rosetta: {emul_hits}")

            pstate = parse_progress_state(unix_out, stdout_path)
            if pstate["workload_started"] and workload_start_mono is None:
                workload_start_mono = now_mono

            eff_pct = pstate["progress_pct"]
            if eff_pct is None and workload_start_mono is not None:
                eff_pct = min(99.9, ((now_mono - workload_start_mono) / 60.10) * 100.0)

            if (
                args.screenshot_at_pct is not None
                and not screenshot_taken
                and rc is None
                and ((eff_pct is not None and eff_pct >= args.screenshot_at_pct)
                     or (args.loop_frame is not None and (now_mono - t_start_mono) >= 1.5))
            ):
                try:
                    ps_txt = query_ps_rows_live()
                    pgid_pids = list(find_pgid_pids(ps_txt, pgid))
                    if child_pid is not None and child_pid != pgid:
                        pgid_pids.extend(find_pgid_pids(ps_txt, child_pid))
                    win = select_target_window(
                        list_onscreen_windows(),
                        child_pid=child_pid,
                        pgid_pids=pgid_pids,
                        keywords=WORKLOADS[args.workload]["window_keywords"],
                    )
                    if win is not None:
                        shot_png = os.path.join(leg_dir, f"{arm_label}_screenshot.png")
                        capture_window_screenshot(win["wid"], shot_png)
                        screenshot_taken = True
                        leg_record["screenshot_path"] = shot_png
                        leg_record["screenshot_wid"] = win["wid"]
                except Exception as exc:
                    screenshot_taken = True
                    leg_record["screenshot_error"] = str(exc)
                    print(f"WARN [3dmark] screenshot capture failed: {exc}", file=sys.stderr, flush=True)

            if rc is not None:
                break
            if now_mono >= deadline:
                timed_out = True
                _kill_leg_tree(grace=5.0)
                rc = TIMEOUT_EXIT_CODE
                break
            time.sleep(0.2)

        if timed_out:
            rc = TIMEOUT_EXIT_CODE
        elif rc is None:
            rc = proc.returncode if proc is not None and proc.returncode is not None else 1
        elif rc < 0:
            rc = 128 + (-rc)

        leg_record["returncode"] = rc
        leg_record["wall_sec"] = round(time.time() - t_start_wall, 3)
        leg_record["thermal_end"] = read_thermal_state()

        if os.path.isfile(unix_out):
            local_out = os.path.join(leg_dir, "out.json")
            shutil.copy2(unix_out, local_out)
        else:
            local_out = None

        if args.mode == "frames" and unix_frames_dir and os.path.isdir(unix_frames_dir):
            dest_frames = frames_dest_fn(leg_dir, arm_label) if frames_dest_fn else os.path.join(leg_dir, "frames")
            os.makedirs(dest_frames, exist_ok=True)
            moved = []
            for src_png in list_exported_frames(unix_frames_dir):
                dst_png = os.path.join(dest_frames, os.path.basename(src_png))
                shutil.move(src_png, dst_png)
                moved.append(dst_png)
            leg_record["frames"] = moved

        if timed_out:
            leg_record["status"] = "TIMEOUT"
            leg_record["error"] = f"leg exceeded --duration {args.duration}s"
            return leg_record

        if api == "vulkan" and expected_ino is not None and not lsof_checked:
            leg_record["status"] = "FAIL"
            leg_record["error"] = f"lsof never verified live mapped {expected_dylib} (ino={expected_ino})"
            return leg_record

        allow_windowed = bool(args.offscreen_mosaic)

        if args.mode == "frames":
            if rc != 0:
                leg_record["status"] = "FAIL"
                leg_record["error"] = f"frames workload exited rc={rc}"
                return leg_record
            if not leg_record["frames"]:
                leg_record["status"] = "FAIL"
                leg_record["error"] = "no PNG frames exported"
                return leg_record
            if local_out and os.path.isfile(local_out):
                leg_record["metrics"] = parse_3dmark_output(
                    local_out,
                    mode="frames",
                    allow_windowed=allow_windowed,
                    require_timeseries=False,
                    workload=workload_key,
                    preset=args.preset,
                )
            leg_record["status"] = "PASS"
            return leg_record

        if rc != 0:
            leg_record["status"] = "FAIL"
            leg_record["error"] = f"workload exited rc={rc}"
            return leg_record
        if not local_out or not os.path.isfile(local_out):
            leg_record["status"] = "FAIL"
            leg_record["error"] = "missing --out JSON result file"
            return leg_record

        metrics = parse_3dmark_output(
            local_out,
            mode="perf",
            allow_windowed=allow_windowed,
            workload=workload_key,
            preset=args.preset,
        )
        leg_record["metrics"] = metrics
        leg_record["status"] = "PASS"
        return leg_record

    except _SignalAbort:
        if pgid is not None:
            _kill_leg_tree(grace=3.0)
        raise
    except Exception as exc:
        if pgid is not None:
            _kill_leg_tree(grace=3.0)
        leg_record["status"] = "FAIL"
        leg_record["error"] = str(exc)
        if leg_record["returncode"] is None:
            leg_record["returncode"] = 1
        return leg_record
    finally:
        if proc is not None and proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        for tmp_f in (unix_in, unix_out):
            if tmp_f and os.path.exists(tmp_f):
                try:
                    os.unlink(tmp_f)
                except OSError:
                    pass
        if unix_frames_dir and os.path.isdir(unix_frames_dir):
            try:
                shutil.rmtree(unix_frames_dir)
            except OSError:
                pass


# ---------- Leg Plan & CLI Parser ----------


def resolve_candidate_dylib_arg(dylib_arg):
    if dylib_arg:
        return os.path.abspath(dylib_arg)
    env_dy = os.environ.get("YAMVK_DYLIB", "").strip()
    if env_dy:
        return os.path.abspath(env_dy)
    return None


def build_leg_plan(args):
    """Build ordered list of warmup and timed leg specifications."""
    plan = []
    cand_dylib = resolve_candidate_dylib_arg(args.dylib)
    if args.abba_against:
        base_dylib = os.path.abspath(args.abba_against)
        if args.warmup:
            plan.append({"arm_label": "A_baseline", "api": "vulkan", "dylib": base_dylib, "warmup": True})
            plan.append({"arm_label": "B_candidate", "api": "vulkan", "dylib": cand_dylib, "warmup": True})
        for blk_idx in range(args.runs):
            for suffix, lbl, dy in (
                ("a1", "A_baseline", base_dylib),
                ("b1", "B_candidate", cand_dylib),
                ("b2", "B_candidate", cand_dylib),
                ("a2", "A_baseline", base_dylib),
            ):
                plan.append(
                    {
                        "arm_label": lbl,
                        "block_idx": blk_idx,
                        "slot": suffix,
                        "api": "vulkan",
                        "dylib": dy,
                        "warmup": False,
                    }
                )
        return plan

    if args.abba:
        if args.warmup:
            plan.append({"arm_label": "vulkan", "api": "vulkan", "dylib": cand_dylib, "warmup": True})
            plan.append({"arm_label": "dx12", "api": "dx12", "dylib": None, "warmup": True})
        for blk_idx in range(args.runs):
            for suffix, api in (
                ("a1", "vulkan"),
                ("b1", "dx12"),
                ("b2", "dx12"),
                ("a2", "vulkan"),
            ):
                plan.append(
                    {
                        "arm_label": api,
                        "block_idx": blk_idx,
                        "slot": suffix,
                        "api": api,
                        "dylib": cand_dylib if api == "vulkan" else None,
                        "warmup": False,
                    }
                )
        return plan

    apis = ["vulkan", "dx12"] if args.api == "both" else [args.api]
    if args.warmup:
        for api in apis:
            plan.append(
                {
                    "arm_label": api,
                    "api": api,
                    "dylib": cand_dylib if api == "vulkan" else None,
                    "warmup": True,
                }
            )
    for rep in range(args.runs):
        for api in apis:
            plan.append(
                {
                    "arm_label": api,
                    "rep": rep,
                    "api": api,
                    "dylib": cand_dylib if api == "vulkan" else None,
                    "warmup": False,
                }
            )
    return plan


def resolve_cooldown_sec(args):
    if args.cooldown_sec is not None:
        return float(args.cooldown_sec)
    if args.abba or args.abba_against or args.runs > 1 or args.warmup:
        return 60.0
    return 0.0


def parse_frame_range_str(raw):
    m = re.match(r"^\s*(\d+)\s*:\s*(\d+)\s*$", raw or "")
    if not m:
        raise ValueError(f"--frame-range must be A:B non-negative integers, got {raw!r}")
    a, b = int(m.group(1)), int(m.group(2))
    if b < a:
        raise ValueError(f"--frame-range end ({b}) must be >= begin ({a})")
    return (a, b)


def build_parser():
    ap = argparse.ArgumentParser(description="3DMark Solar Bay Extreme & Steel Nomad CLI runner")
    ap.add_argument(
        "--cx-root",
        default=None,
        help="CrossOver SharedSupport/CrossOver directory (default: $CX_ROOT or auto-detected CrossOver.app)",
    )
    ap.add_argument(
        "--bottle-dir",
        default=None,
        help="3DMark CrossOver bottle directory (default: $CX_BOTTLE_DIR / $CX_BOTTLE_PATH / ~/Library/.../3DMark)",
    )
    ap.add_argument("--workload", choices=sorted(WORKLOADS.keys()), default="solarbay")
    ap.add_argument("--arch", choices=["auto", "arm64", "x64"], default="auto")
    ap.add_argument("--api", choices=["vulkan", "dx12", "both"], default=None)
    ap.add_argument("--mode", choices=["perf", "frames"], default="perf")
    ap.add_argument("--preset", choices=list(_ALL_PRESETS), default=None)
    ap.add_argument("--rt-mode", choices=["pipeline", "inline"], default="pipeline")
    ap.add_argument(
        "--dylib",
        default=None,
        help="Candidate universal libMoltenVK.dylib path (default: $YAMVK_DYLIB or CrossOver bottle's deployed dylib)",
    )
    ap.add_argument("--abba-against", default=None, help="Baseline dylib for balanced A->B->B->A against --dylib")
    ap.add_argument("--abba", action="store_true", help="With --api both, run balanced Vulkan->DX12->DX12->Vulkan")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--warmup", action="store_true")
    ap.add_argument("--loop-frame", type=int, default=None)
    ap.add_argument("--offscreen-mosaic", action="store_true", help="Enable deterministic offscreen_mosaic (fixed_fps=30)")
    ap.add_argument("--frame-range", default=None, help="A:B frame range for --mode frames")
    ap.add_argument("--frame-stride", type=int, default=1)
    ap.add_argument("--screenshot-at-pct", type=float, default=None)
    ap.add_argument("--mvk-env", action="append", default=[], metavar="KEY=VAL")
    ap.add_argument("--cooldown-sec", type=float, default=None)
    ap.add_argument("--target-thermal", type=int, default=0)
    ap.add_argument("--sanitize-bottle-conf", action="store_true")
    ap.add_argument("--stop-bottle", action="store_true", help="Safely stop running 3DMark bottle processes and exit")
    ap.add_argument("--require-clean-bottle", action="store_true", help="Fail pre-flight if 3DMark bottle/wineserver/libMoltenVK maps exist")
    ap.add_argument("--keep-deployed", action="store_true")
    ap.add_argument("--out-dir", default=None, help="Output directory (default: ./3dmark_results/<workload>/run-<ts>)")
    ap.add_argument("--duration", type=int, default=240, help="Per-leg timeout in seconds")
    return ap


def validate_args(ap, args):
    standalone_flags = []
    if args.sanitize_bottle_conf:
        standalone_flags.append("--sanitize-bottle-conf")
    if args.stop_bottle:
        standalone_flags.append("--stop-bottle")

    if len(standalone_flags) > 1:
        ap.error(f"conflicting standalone actions: {' '.join(standalone_flags)}")

    if standalone_flags:
        conflicts = []
        if args.api is not None:
            conflicts.append("--api")
        if args.workload != "solarbay":
            conflicts.append("--workload")
        if args.arch != "auto":
            conflicts.append("--arch")
        if args.mode != "perf":
            conflicts.append("--mode")
        if args.preset is not None:
            conflicts.append("--preset")
        if args.rt_mode != "pipeline":
            conflicts.append("--rt-mode")
        if args.dylib is not None:
            conflicts.append("--dylib")
        if args.abba_against is not None:
            conflicts.append("--abba-against")
        if args.abba:
            conflicts.append("--abba")
        if args.runs != 1:
            conflicts.append("--runs")
        if args.warmup:
            conflicts.append("--warmup")
        if args.loop_frame is not None:
            conflicts.append("--loop-frame")
        if args.offscreen_mosaic:
            conflicts.append("--offscreen-mosaic")
        if args.frame_range is not None:
            conflicts.append("--frame-range")
        if args.screenshot_at_pct is not None:
            conflicts.append("--screenshot-at-pct")
        if args.mvk_env:
            conflicts.append("--mvk-env")
        if args.require_clean_bottle:
            conflicts.append("--require-clean-bottle")
        if args.keep_deployed:
            conflicts.append("--keep-deployed")
        if args.out_dir is not None:
            conflicts.append("--out-dir")
        if conflicts:
            ap.error(f"{standalone_flags[0]} cannot be combined with run flags: {', '.join(conflicts)}")
        args.parsed_frame_range = None
        return

    if args.api is None:
        ap.error("--api {vulkan,dx12,both} is required unless --sanitize-bottle-conf or --stop-bottle")
    wl = WORKLOADS[args.workload]
    if args.preset is None:
        args.preset = wl["default_preset"]
    elif args.preset not in wl["presets"]:
        ap.error(
            f"--preset {args.preset!r} is invalid for --workload {args.workload!r} "
            f"(valid: {sorted(wl['presets'].keys())})"
        )
    if args.runs < 1:
        ap.error("--runs must be >= 1")
    if args.duration <= 0:
        ap.error("--duration must be > 0")
    if args.screenshot_at_pct is not None and not (0.0 <= args.screenshot_at_pct <= 100.0):
        ap.error("--screenshot-at-pct must be within [0, 100]")
    if args.frame_stride < 1:
        ap.error("--frame-stride must be >= 1")
    if args.cooldown_sec is not None and args.cooldown_sec < 0.0:
        ap.error("--cooldown-sec must be >= 0")
    if args.loop_frame is not None and args.loop_frame < 0:
        ap.error("--loop-frame must be >= 0")
    if args.target_thermal < -1 or args.target_thermal > 3:
        ap.error("--target-thermal must be in -1..3")

    if (args.abba or args.abba_against) and args.mode != "perf":
        ap.error("--abba and --abba-against require --mode perf")

    if args.abba and args.api != "both":
        ap.error("--abba requires --api both")
    if args.abba_against:
        if args.api != "vulkan":
            ap.error("--abba-against requires --api vulkan")
        if args.keep_deployed:
            ap.error("--keep-deployed cannot be combined with --abba-against")
        if resolve_candidate_dylib_arg(args.dylib) is None:
            ap.error("--abba-against requires --dylib (or YAMVK_DYLIB env var)")
    if args.mode == "frames" and args.loop_frame is not None:
        ap.error("--loop-frame cannot be combined with --mode frames")
    if args.offscreen_mosaic and args.loop_frame is not None:
        ap.error("--offscreen-mosaic cannot be combined with --loop-frame")

    if args.mode == "frames":
        if not args.frame_range:
            ap.error("--mode frames requires --frame-range A:B")
        try:
            args.parsed_frame_range = parse_frame_range_str(args.frame_range)
        except ValueError as exc:
            ap.error(str(exc))
    else:
        args.parsed_frame_range = None

    try:
        parse_mvk_env_list(args.mvk_env)
    except ValueError as exc:
        ap.error(str(exc))


# ---------- Orchestrator ----------


def _default_thermal_wait_s():
    raw = os.environ.get("YAMVK_3DMARK_THERMAL_WAIT_S", "").strip()
    if not raw:
        return 480.0
    try:
        val = float(raw)
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError("non-positive")
        return val
    except ValueError:
        print(
            f"WARN [3dmark] invalid YAMVK_3DMARK_THERMAL_WAIT_S={raw!r}; falling back to 480.0s",
            file=sys.stderr,
            flush=True,
        )
        return 480.0


def run_harness(
    args,
    bottle_dir,
    cx_root,
    cx_home=DEFAULT_CX_HOME,
    cx_bottle_path=None,
    cx_managed_bottle_path=DEFAULT_CX_MANAGED_BOTTLE_PATH,
):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    workload_key = args.workload
    out_base = os.path.join(os.getcwd(), "3dmark_results", WORKLOADS[workload_key]["out_subdir"])
    out_dir = os.path.abspath(args.out_dir or os.path.join(out_base, f"run-{stamp}"))
    eff_arch = resolve_bottle_arch(args.arch, bottle_dir)
    cooldown_sec = resolve_cooldown_sec(args)
    plan = build_leg_plan(args)
    uses_dylib_swap = any(leg.get("dylib") is not None for leg in plan)
    multi_api_or_abba = (args.api == "both") or bool(args.abba) or bool(args.abba_against)
    need_clean_preflight = bool(args.require_clean_bottle) or uses_dylib_swap or multi_api_or_abba

    def _run_preflight():
        if not need_clean_preflight:
            return None
        st = inspect_bottle_state(bottle_dir, cx_root)
        return assert_clean_bottle_preflight(
            st,
            require_clean_bottle=bool(args.require_clean_bottle),
            uses_dylib_swap=uses_dylib_swap,
            multi_api_or_abba=multi_api_or_abba,
        )

    pre_err = _run_preflight()
    if pre_err:
        print(f"ERROR [3dmark] {pre_err}", file=sys.stderr, flush=True)
        return 2

    os.makedirs(out_dir, exist_ok=True)
    is_single_leg = len(plan) == 1

    def _frames_dest_for_leg(leg_dir, _arm_label):
        return os.path.join(out_dir, "frames") if is_single_leg else os.path.join(leg_dir, "frames")

    swap_mgr = (
        DylibSwapManager(cx_root, os.path.join(out_dir, "rollback_backup"), keep_deployed=args.keep_deployed)
        if uses_dylib_swap
        else None
    )

    cand_dylib = resolve_candidate_dylib_arg(args.dylib)
    manifest = {
        "schema_version": 1,
        "started_at": datetime.datetime.now().astimezone().isoformat(),
        "cli": {
            "cx_root": os.path.abspath(cx_root),
            "bottle_dir": os.path.abspath(bottle_dir),
            "workload": workload_key,
            "arch": eff_arch,
            "api": args.api,
            "mode": args.mode,
            "preset": args.preset,
            "rt_mode": args.rt_mode,
            "dylib": cand_dylib,
            "abba_against": os.path.abspath(args.abba_against) if args.abba_against else None,
            "abba": bool(args.abba),
            "runs": args.runs,
            "warmup": bool(args.warmup),
            "loop_frame": args.loop_frame,
            "offscreen_mosaic": bool(args.offscreen_mosaic),
            "frame_range": args.frame_range,
            "frame_stride": args.frame_stride,
            "screenshot_at_pct": args.screenshot_at_pct,
            "cooldown_sec": cooldown_sec,
            "target_thermal": args.target_thermal,
            "require_clean_bottle": bool(args.require_clean_bottle),
            "keep_deployed": bool(args.keep_deployed),
            "duration_per_leg": args.duration,
            "out_dir": out_dir,
        },
        "mvk_env_overrides": parse_mvk_env_list(args.mvk_env),
        "host_precheck": {
            "power": read_power_info(),
            "display": read_display_info(),
            "thermal_initial": read_thermal_state(),
        },
        "legs": [],
        "abba_summary": None,
        "rollback": [],
        "verdict": "RUNNING",
    }

    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)

    def _on_sig(signum, _frame):
        raise _SignalAbort(signum)

    signal.signal(signal.SIGINT, _on_sig)
    signal.signal(signal.SIGTERM, _on_sig)

    any_timeout = False
    any_fail = False
    try:
        if swap_mgr is not None:
            swap_mgr.snapshot()

        prev_was_warmup = False
        for idx, leg_spec in enumerate(plan):
            is_warmup = bool(leg_spec.get("warmup", False))
            if idx > 0 and cooldown_sec > 0.0 and (not is_warmup or not prev_was_warmup):
                print(f"[3dmark] cooldown {cooldown_sec:.0f}s before leg {idx + 1}/{len(plan)}", file=sys.stderr, flush=True)
                time.sleep(cooldown_sec)
            prev_was_warmup = is_warmup

            if not is_warmup and args.target_thermal is not None and args.target_thermal >= 0:
                wait_for_target_thermal(
                    args.target_thermal,
                    max_wait_s=_default_thermal_wait_s(),
                )

            tag = f"{idx + 1:02d}_{'warmup_' if is_warmup else ''}{leg_spec['arm_label']}"
            if "slot" in leg_spec:
                tag = f"{idx + 1:02d}_b{leg_spec['block_idx'] + 1}_{leg_spec['slot']}_{leg_spec['arm_label']}"
            leg_dir = os.path.join(out_dir, f"leg_{tag}")

            rec = run_single_leg(
                leg_spec=leg_spec,
                args=args,
                leg_dir=leg_dir,
                bottle_dir=bottle_dir,
                cx_root=cx_root,
                cx_home=cx_home,
                cx_bottle_path=cx_bottle_path,
                cx_managed_bottle_path=cx_managed_bottle_path,
                swap_mgr=swap_mgr,
                frames_dest_fn=_frames_dest_for_leg,
            )
            rec["leg_index"] = idx + 1
            rec["leg_dir"] = leg_dir
            manifest["legs"].append(rec)

            if rec["status"] == "TIMEOUT":
                any_timeout = True
            elif rec["status"] != "PASS":
                any_fail = True

            if len(plan) > 1 or uses_dylib_swap:
                try:
                    rec["drain"] = drain_leg_between_runs(
                        bottle_dir,
                        cx_root,
                        child_pid=rec.get("child_pid"),
                        wineserver_wait_timeout_s=15.0,
                        arch=eff_arch,
                    )
                except Exception as exc:
                    rec["drain_error"] = str(exc)
                    any_fail = True
                    print(f"ERROR [3dmark] inter-leg drain failed: {exc}", file=sys.stderr, flush=True)
                    atomic_write_text(
                        os.path.join(out_dir, "run_manifest.json"),
                        json.dumps(manifest, indent=2) + "\n",
                    )
                    break

            atomic_write_text(
                os.path.join(out_dir, "run_manifest.json"),
                json.dumps(manifest, indent=2) + "\n",
            )

        timed_legs = [r for r in manifest["legs"] if not r.get("warmup")]
        if (args.abba or args.abba_against) and not any_fail and not any_timeout and args.mode == "perf":
            blocks = []
            for blk_i in range(args.runs):
                chunk = timed_legs[blk_i * 4 : (blk_i + 1) * 4]
                if len(chunk) == 4 and all(c.get("metrics") for c in chunk):
                    blocks.append(tuple(c["metrics"] for c in chunk))
            if blocks:
                arm_a = "A_baseline" if args.abba_against else "vulkan"
                arm_b = "B_candidate" if args.abba_against else "dx12"
                manifest["abba_summary"] = compute_abba_summary(blocks, arm_a, arm_b)

        if any_timeout:
            manifest["verdict"] = "TIMEOUT"
            rc_final = TIMEOUT_EXIT_CODE
        elif any_fail:
            manifest["verdict"] = "FAIL"
            rc_final = 1
        else:
            manifest["verdict"] = "PASS"
            rc_final = 0
        return rc_final

    except _SignalAbort as exc:
        manifest["verdict"] = f"ABORT_SIGNAL_{exc.signum}"
        return 128 + exc.signum
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if swap_mgr is not None:
            try:
                manifest["rollback"] = swap_mgr.restore()
            except Exception as exc:
                manifest["rollback_error"] = str(exc)
        manifest["finished_at"] = datetime.datetime.now().astimezone().isoformat()
        atomic_write_text(
            os.path.join(out_dir, "run_manifest.json"),
            json.dumps(manifest, indent=2) + "\n",
        )
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
        _print_summary(manifest)


def _print_summary(manifest):
    print(f"3DMARK_VERDICT={manifest.get('verdict')} out_dir={manifest['cli']['out_dir']}")
    for leg in manifest.get("legs", []):
        m = leg.get("metrics") or {}
        extra = ""
        if m and m.get("score") is not None and m.get("mean_fps") is not None:
            pct_str = ""
            if m.get("p50_ms") is not None and m.get("p95_ms") is not None and m.get("p99_ms") is not None:
                pct_str = f" p50={m.get('p50_ms'):.2f}ms p95={m.get('p95_ms'):.2f}ms p99={m.get('p99_ms'):.2f}ms"
            extra = f" score={m.get('score')} mean_fps={m.get('mean_fps'):.3f}{pct_str}"
        elif leg.get("frames"):
            extra = f" frames={len(leg['frames'])}"
        print(
            f"  leg[{leg.get('leg_index')}]: arm={leg['arm']} api={leg['api']} warmup={leg['warmup']}"
            f" status={leg['status']} rc={leg.get('returncode')}{extra}"
            + (f" err={leg['error']}" if leg.get("error") else "")
        )
    abba = manifest.get("abba_summary")
    if abba and abba.get("metrics"):
        sc = abba["metrics"].get("score")
        mf = abba["metrics"].get("mean_fps")
        if sc:
            print(
                f"  ABBA({abba['arm_b']}/{abba['arm_a']}): score_ratio={sc['geomean_ratio_b_over_a']:.4f}"
                f" ({sc['delta_pct_b_vs_a']:+.2f}%) a_mean={sc['a_mean']:.1f} b_mean={sc['b_mean']:.1f}"
            )
        if mf:
            print(
                f"  ABBA_FPS({abba['arm_b']}/{abba['arm_a']}): ratio={mf['geomean_ratio_b_over_a']:.4f}"
                f" ({mf['delta_pct_b_vs_a']:+.2f}%)"
            )


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    validate_args(ap, args)

    bottle_dir = os.path.abspath(args.bottle_dir) if args.bottle_dir else resolve_default_bottle_dir()
    cx_root = normalize_cx_root(args.cx_root) if args.cx_root else resolve_default_cx_root()

    if args.sanitize_bottle_conf:
        conf_path = os.path.join(bottle_dir, "cxbottle.conf")
        res = sanitize_bottle_conf(conf_path)
        print(
            f"SANITIZE_BOTTLE_CONF path={res['path']} changed={res['changed']} removed={res['removed']}"
        )
        return 0

    if args.stop_bottle:
        res = stop_bottle_processes(bottle_dir, cx_root)
        rem = res["state"]["steam_pids"] + res["state"]["app_pids"] + res["state"]["wineserver_pids"]
        print(
            f"STOP_BOTTLE bottle={bottle_dir} stopped_cleanly={res['stopped_cleanly']} "
            f"actions={len(res['actions'])} remaining={rem}"
        )
        return 0 if res["stopped_cleanly"] else 1

    return run_harness(args, bottle_dir=bottle_dir, cx_root=cx_root)


if __name__ == "__main__":
    sys.exit(main())
