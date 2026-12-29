#!/usr/bin/env python3
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
"""Idempotent CLI for managing [EnvironmentVariables] in a CrossOver cxbottle.conf.

Preserves symlinks (resolves canonical target via os.path.realpath), preserves file
permissions, writes atomically via temp file + fsync + os.replace, and never alters
[Bottle] metadata or [ManagedUpdatePolicy] rules.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:;.*)?$")
_ENV_KV_RE = re.compile(r'^\s*"([^"]+)"\s*=\s*"([^"]*)"\s*(?:;.*)?$')
_KEY_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SLOT_BEGIN = ";;----- BEGIN spoof_identity.sh IDENTITY SLOT"
_SLOT_END = ";;----- END spoof_identity.sh IDENTITY SLOT"
_SLOT_SPOOF_KEY_RE = re.compile(r'^\s*;*\s*"?(MVK_CONFIG_SPOOF_[A-Z0-9_]+)"?\s*=')


def default_bottle_dir() -> Path:
    env_dir = os.environ.get("CX_BOTTLE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    cx_bp = os.environ.get("CX_BOTTLE_PATH", "").strip()
    bottle_name = os.environ.get("CX_BOTTLE", "Steam").strip() or "Steam"
    if cx_bp:
        p = Path(cx_bp)
        if (p / "cxbottle.conf").exists():
            return p
        return p / bottle_name
    return Path.home() / "Library" / "Application Support" / "CrossOver" / "Bottles" / bottle_name


def resolve_conf_target(conf_path: Path) -> Path:
    if conf_path.is_symlink() and not conf_path.exists():
        raise FileNotFoundError(f"dangling symlink at {conf_path} (refusing to replace)")
    if not conf_path.is_file():
        raise FileNotFoundError(f"cxbottle.conf not found at {conf_path}")
    real = Path(os.path.realpath(conf_path))
    if not real.is_file():
        raise FileNotFoundError(f"resolved conf target is not a regular file: {real}")
    return real


def parse_env_vars(text: str) -> Dict[str, str]:
    """Return active [EnvironmentVariables] key -> value map (last assignment wins)."""
    in_env = False
    result: Dict[str, str] = {}
    for line in text.splitlines():
        m_sec = _SECTION_RE.match(line)
        if m_sec:
            in_env = m_sec.group(1).strip().lower() == "environmentvariables"
            continue
        if not in_env:
            continue
        stripped = line.lstrip()
        if not stripped or stripped.startswith((";", "#")):
            continue
        m_kv = _ENV_KV_RE.match(line)
        if m_kv:
            result[m_kv.group(1)] = m_kv.group(2)
    return result


def parse_profile_file(profile_path: Path) -> Tuple[List[Tuple[str, str]], List[str]]:
    """Extract ordered (key, value) pairs and optional IDENTITY SLOT block from a profile conf."""
    raw = profile_path.read_text(encoding="utf-8")
    in_env = False
    pairs: List[Tuple[str, str]] = []
    slot_lines: List[str] = []
    in_slot = False
    for line in raw.splitlines():
        m_sec = _SECTION_RE.match(line)
        if m_sec:
            in_env = m_sec.group(1).strip().lower() == "environmentvariables"
            in_slot = False
            continue
        if not in_env:
            continue
        if line.startswith(_SLOT_BEGIN):
            in_slot = True
            slot_lines = [line]
            continue
        if in_slot:
            slot_lines.append(line)
            if line.startswith(_SLOT_END):
                in_slot = False
            continue
        stripped = line.lstrip()
        if not stripped or stripped.startswith((";", "#")):
            continue
        m_kv = _ENV_KV_RE.match(line)
        if m_kv:
            pairs.append((m_kv.group(1), m_kv.group(2)))
    return pairs, slot_lines


def _split_sections(lines: List[str]) -> Tuple[int, int]:
    """Return (env_start_idx, env_end_idx) slice bounds for [EnvironmentVariables].

    env_start_idx is the index of the `[EnvironmentVariables]` header line, or -1 if absent.
    env_end_idx is the index of the next `[Section]` header line, or len(lines).
    """
    env_start = -1
    env_end = len(lines)
    for i, line in enumerate(lines):
        m_sec = _SECTION_RE.match(line)
        if not m_sec:
            continue
        sec_name = m_sec.group(1).strip().lower()
        if env_start == -1:
            if sec_name == "environmentvariables":
                env_start = i
        else:
            env_end = i
            break
    return env_start, env_end


def apply_env_mutations(
    text: str,
    updates: Dict[str, str],
    removals: List[str],
    insert_slot: Optional[List[str]] = None,
) -> str:
    """Apply key updates/removals (and optional IDENTITY SLOT insertion/replacement) inside [EnvironmentVariables]."""
    lines = text.splitlines()
    env_start, env_end = _split_sections(lines)
    if env_start == -1:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append("[EnvironmentVariables]")
        env_start = len(lines) - 1
        env_end = len(lines)

    prefix = lines[: env_start + 1]
    body = lines[env_start + 1 : env_end]
    suffix = lines[env_end:]

    slot_begin_idx: Optional[int] = None
    slot_end_idx: Optional[int] = None
    slot_keys: set[str] = set()
    if insert_slot:
        if not (
            len(insert_slot) >= 2
            and insert_slot[0].rstrip("\r").startswith(_SLOT_BEGIN)
            and insert_slot[-1].rstrip("\r").startswith(_SLOT_END)
        ):
            raise ValueError("profile contains malformed IDENTITY SLOT block")
        for sl in insert_slot:
            m_sk = _SLOT_SPOOF_KEY_RE.match(sl)
            if m_sk:
                slot_keys.add(m_sk.group(1))
            m_kv = _ENV_KV_RE.match(sl)
            if m_kv:
                slot_keys.add(m_kv.group(1))

        begin_idxs = [i for i, ln in enumerate(body) if ln.rstrip("\r").startswith(_SLOT_BEGIN)]
        end_idxs = [i for i, ln in enumerate(body) if ln.rstrip("\r").startswith(_SLOT_END)]
        if len(begin_idxs) > 1 or len(end_idxs) > 1 or len(begin_idxs) != len(end_idxs):
            raise ValueError(
                f"malformed IDENTITY SLOT markers in [EnvironmentVariables] "
                f"(begin={len(begin_idxs)}, end={len(end_idxs)})"
            )
        if begin_idxs:
            if begin_idxs[0] >= end_idxs[0]:
                raise ValueError("IDENTITY SLOT BEGIN marker must precede END marker")
            slot_begin_idx = begin_idxs[0]
            slot_end_idx = end_idxs[0]

    remove_set = set(removals)
    updated_keys: set[str] = set()
    new_body: List[str] = []
    slot_replaced = False

    for idx, line in enumerate(body):
        if slot_begin_idx is not None and slot_end_idx is not None:
            if idx == slot_begin_idx:
                assert insert_slot is not None
                new_body.extend(insert_slot)
                updated_keys.update(slot_keys)
                slot_replaced = True
                continue
            if slot_begin_idx < idx <= slot_end_idx:
                continue

        if slot_keys:
            m_sk = _SLOT_SPOOF_KEY_RE.match(line)
            if m_sk and m_sk.group(1) in slot_keys:
                continue

        stripped = line.lstrip()
        if not stripped or stripped.startswith((";", "#")):
            new_body.append(line)
            continue
        m_kv = _ENV_KV_RE.match(line)
        if not m_kv:
            new_body.append(line)
            continue
        k = m_kv.group(1)
        if k in remove_set or k in slot_keys:
            continue
        if k in updates:
            if k not in updated_keys:
                new_body.append(f'"{k}" = "{updates[k]}"')
                updated_keys.add(k)
            continue
        new_body.append(line)

    # Trim trailing blank lines inside section before appending new entries
    trailing_blanks: List[str] = []
    while new_body and new_body[-1].strip() == "":
        trailing_blanks.append(new_body.pop())

    if insert_slot and not slot_replaced:
        if new_body:
            new_body.append("")
        new_body.extend(insert_slot)
        updated_keys.update(slot_keys)

    for k, v in updates.items():
        if k not in updated_keys:
            new_body.append(f'"{k}" = "{v}"')
            updated_keys.add(k)

    new_body.extend(reversed(trailing_blanks))
    out_lines = prefix + new_body + suffix
    return "\n".join(out_lines) + "\n"


def atomic_write_preserve_mode(target: Path, content: str, backup: bool = False) -> Optional[Path]:
    mode = target.stat().st_mode & 0o777
    bak_path: Optional[Path] = None
    if backup:
        bak_path = target.with_name(f"{target.name}.bak")
        shutil.copy2(target, bak_path)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=str(target.parent),
            prefix=f".{target.name}.ctl.",
            delete=False,
            encoding="utf-8",
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return bak_path


def parse_kv_arg(raw: str) -> Tuple[str, str]:
    if "=" not in raw:
        raise ValueError(f"expected KEY=VALUE, got {raw!r}")
    key, val = raw.split("=", 1)
    if not _KEY_NAME_RE.match(key):
        raise ValueError(f"invalid environment variable name: {key!r}")
    if '"' in val or "\n" in val or "\r" in val:
        raise ValueError(f"value for {key!r} must not contain quotes or newlines")
    return key, val


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Manage [EnvironmentVariables] in a CrossOver bottle cxbottle.conf"
    )
    ap.add_argument(
        "--bottle",
        type=str,
        default=None,
        help="CrossOver bottle directory (default: $CX_BOTTLE_DIR / $CX_BOTTLE_PATH / ~/Library/.../Steam)",
    )
    ap.add_argument(
        "--conf",
        type=str,
        default=None,
        help="Explicit cxbottle.conf path (overrides --bottle)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", help="Show active [EnvironmentVariables] entries")
    p_show.add_argument("--prefix", default="", help="Filter variable names by prefix (e.g. MVK_)")

    p_set = sub.add_parser("set", help="Set or update KEY=VALUE entries in [EnvironmentVariables]")
    p_set.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    p_set.add_argument("--backup", action="store_true", help="Write <conf>.bak before editing")
    p_set.add_argument("--dry-run", action="store_true", help="Print resulting active env without writing")

    p_unset = sub.add_parser("unset", help="Remove active keys from [EnvironmentVariables]")
    p_unset.add_argument("keys", nargs="+", metavar="KEY")
    p_unset.add_argument("--backup", action="store_true", help="Write <conf>.bak before editing")
    p_unset.add_argument("--dry-run", action="store_true", help="Print resulting active env without writing")

    p_prof = sub.add_parser(
        "apply-profile",
        help="Merge [EnvironmentVariables] entries from a games/<slug>/cxbottle.env.conf profile",
    )
    p_prof.add_argument("profile", type=Path, help="Path to cxbottle.env.conf profile")
    p_prof.add_argument(
        "--clear-mvk",
        action="store_true",
        help="Remove existing MVK_* entries under [EnvironmentVariables] before applying the profile",
    )
    p_prof.add_argument("--backup", action="store_true", help="Write <conf>.bak before editing")
    p_prof.add_argument("--dry-run", action="store_true", help="Preview changes without modifying conf")

    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    if args.conf is not None:
        if not args.conf.strip():
            print("ERROR: --conf requires a non-empty cxbottle.conf path", file=sys.stderr)
            return 2
        conf_path = Path(args.conf)
    elif args.bottle is not None:
        if not args.bottle.strip():
            print(
                "ERROR: --bottle requires a non-empty bottle directory path "
                "(e.g. ~/Library/Application Support/CrossOver/Bottles/Steam)",
                file=sys.stderr,
            )
            return 2
        conf_path = Path(args.bottle) / "cxbottle.conf"
    else:
        conf_path = default_bottle_dir() / "cxbottle.conf"
    try:
        target = resolve_conf_target(conf_path)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if args.conf is None and args.bottle is not None:
            print(
                "Hint: --bottle expects a specific bottle directory "
                "(e.g. ~/Library/Application Support/CrossOver/Bottles/Steam), "
                "not the parent Bottles directory.",
                file=sys.stderr,
            )
        return 1

    orig_text = target.read_text(encoding="utf-8", errors="replace")

    if args.cmd == "show":
        env_map = parse_env_vars(orig_text)
        shown = 0
        for k, v in env_map.items():
            if args.prefix and not k.startswith(args.prefix):
                continue
            print(f'"{k}" = "{v}"')
            shown += 1
        if shown == 0:
            print("(no matching active [EnvironmentVariables] entries)")
        return 0

    updates: Dict[str, str] = {}
    removals: List[str] = []
    insert_slot: Optional[List[str]] = None

    if args.cmd == "set":
        for raw in args.pairs:
            try:
                k, v = parse_kv_arg(raw)
            except ValueError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 2
            updates[k] = v
    elif args.cmd == "unset":
        for k in args.keys:
            if not _KEY_NAME_RE.match(k):
                print(f"ERROR: invalid environment variable name: {k!r}", file=sys.stderr)
                return 2
            removals.append(k)
    elif args.cmd == "apply-profile":
        if not args.profile.is_file():
            print(f"ERROR: profile not found: {args.profile}", file=sys.stderr)
            return 1
        pairs, slot_lines = parse_profile_file(args.profile)
        if not pairs and not slot_lines:
            print(f"ERROR: profile {args.profile} contains no [EnvironmentVariables] entries", file=sys.stderr)
            return 1
        for k, v in pairs:
            updates[k] = v
        if slot_lines:
            insert_slot = slot_lines
        if args.clear_mvk:
            removals = [k for k in parse_env_vars(orig_text) if k.startswith("MVK_")]

    try:
        new_text = apply_env_mutations(orig_text, updates=updates, removals=removals, insert_slot=insert_slot)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    changed = new_text != orig_text

    if args.dry_run:
        print(f"[dry-run] target={target} changed={changed}")
        new_env = parse_env_vars(new_text)
        old_env = parse_env_vars(orig_text)
        for k in sorted(set(old_env.keys()) | set(new_env.keys())):
            if old_env.get(k) != new_env.get(k):
                print(f"  {k}: {old_env.get(k)!r} -> {new_env.get(k)!r}")
        return 0

    if not changed:
        print(f"unchanged: {target}")
        return 0

    bak = atomic_write_preserve_mode(target, new_text, backup=bool(args.backup))
    if bak is not None:
        print(f"backup   : {bak}")
    print(f"updated  : {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
