#!/usr/bin/env bash
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
#
# Safely deploy a universal (arm64 + x86_64) libMoltenVK.dylib built from
# distal-eng/YamVK into CrossOver's lib/aarch64 and lib/x86_64 (or legacy
# lib64) directories, with lsof checks, automatic backups, and rollback.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

SRC_ARG=""
CX_ROOT_ARG=""
ROLLBACK_TAG=""
LIST_BACKUPS=0
DRY_RUN=0

usage() {
    printf '%s\n' \
        'usage: deploy_yamvk_to_crossover.sh [--src FILE] [--cx-root DIR] [--dry-run]' \
        '       deploy_yamvk_to_crossover.sh [--cx-root DIR] --list-backups' \
        '       deploy_yamvk_to_crossover.sh [--cx-root DIR] --rollback TAG [--dry-run]' \
        '       deploy_yamvk_to_crossover.sh -h|--help'
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

sha256_of() {
    local out
    out="$(/usr/bin/shasum -a 256 "$1" 2>/dev/null)" || return 1
    printf '%s' "${out%% *}"
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --src)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "deploy: --src requires a file path" >&2; usage >&2; exit 2; }
            SRC_ARG="$2"
            shift 2
            ;;
        --cx-root)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "deploy: --cx-root requires a directory" >&2; usage >&2; exit 2; }
            CX_ROOT_ARG="$2"
            shift 2
            ;;
        --list-backups)
            LIST_BACKUPS=1
            shift
            ;;
        --rollback)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "deploy: --rollback requires a backup timestamp tag" >&2; usage >&2; exit 2; }
            ROLLBACK_TAG="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "deploy: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [ "$LIST_BACKUPS" -eq 1 ] && [ -n "$ROLLBACK_TAG" ]; then
    echo "deploy: --list-backups and --rollback are mutually exclusive" >&2
    exit 2
fi

resolve_cx_root() {
    if [ -n "$CX_ROOT_ARG" ]; then
        printf '%s' "$CX_ROOT_ARG"
        return 0
    fi
    if [ -n "${CX_ROOT:-}" ]; then
        printf '%s' "$CX_ROOT"
        return 0
    fi
    local cand=""
    for cand in \
        "${HOME:-}/Applications/CrossOver.app/Contents/SharedSupport/CrossOver" \
        "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"; do
        if [ -n "$cand" ] && [ -d "$cand/lib" ]; then
            printf '%s' "$cand"
            return 0
        fi
    done
    return 1
}

resolve_src_dylib() {
    if [ -n "$SRC_ARG" ]; then
        printf '%s' "$SRC_ARG"
        return 0
    fi
    if [ -n "${YAMVK_DYLIB:-}" ]; then
        printf '%s' "$YAMVK_DYLIB"
        return 0
    fi
    local base="${YAMVK_ROOT:-$REPO/../YamVK}"
    local cand=""
    for cand in \
        "$base/Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib" \
        "$base/Package/Release/MoltenVK/dynamic/dylib/macOS/libMoltenVK.dylib"; do
        if [ -f "$cand" ]; then
            printf '%s' "$cand"
            return 0
        fi
    done
    return 1
}

normalize_cx_root() {
    local _ncr="$1"
    while [ -n "$_ncr" ] && [ "$_ncr" != "/" ] && [ "${_ncr%/}" != "$_ncr" ]; do
        _ncr="${_ncr%/}"
    done
    if [ -d "$_ncr/Contents/SharedSupport/CrossOver" ]; then
        printf '%s' "$_ncr/Contents/SharedSupport/CrossOver"
    else
        printf '%s' "$1"
    fi
}

RESOLVED_ROOT="$(resolve_cx_root)" || die "CrossOver installation not found; pass --cx-root DIR or set CX_ROOT"
RESOLVED_ROOT="$(normalize_cx_root "$RESOLVED_ROOT")"
[ -d "$RESOLVED_ROOT" ] || die "CrossOver directory not found: $RESOLVED_ROOT"

TARGET_DIRS=()
for rel in "lib/aarch64" "lib/x86_64"; do
    if [ -d "$RESOLVED_ROOT/$rel" ]; then
        TARGET_DIRS+=("$RESOLVED_ROOT/$rel")
    fi
done
if [ "${#TARGET_DIRS[@]}" -eq 0 ] && [ -d "$RESOLVED_ROOT/lib64" ]; then
    TARGET_DIRS+=("$RESOLVED_ROOT/lib64")
fi
[ "${#TARGET_DIRS[@]}" -gt 0 ] || die "no lib/aarch64, lib/x86_64, or lib64 directories under $RESOLVED_ROOT"

if [ "$LIST_BACKUPS" -eq 1 ]; then
    found=0
    for d in "${TARGET_DIRS[@]}"; do
        echo "=== $d ==="
        for b in "$d"/libMoltenVK.dylib.pre-yamvk-*.bak; do
            if [ -f "$b" ]; then
                found=1
                bn="$(basename "$b")"
                tag="${bn#libMoltenVK.dylib.pre-yamvk-}"
                tag="${tag%.bak}"
                printf '  tag=%s  file=%s\n' "$tag" "$b"
            fi
        done
    done
    if [ "$found" -eq 0 ]; then
        echo "(no pre-yamvk backups found)"
    fi
    exit 0
fi

check_no_open_holders() {
    local holders="" dst=""
    [ -x /usr/sbin/lsof ] || return 0
    for d in "${TARGET_DIRS[@]}"; do
        dst="$d/libMoltenVK.dylib"
        if [ -f "$dst" ]; then
            holders="$(/usr/sbin/lsof -t -- "$dst" 2>/dev/null || true)"
            if [ -n "$holders" ]; then
                die "$dst is currently mapped by PID(s): $(printf '%s' "$holders" | /usr/bin/tr '\n' ' ') — close CrossOver and run Docs/tools/stop_game.sh first"
            fi
        fi
    done
}

TMP_DST=""
cleanup_tmp() {
    if [ -n "${TMP_DST:-}" ] && [ -e "$TMP_DST" ]; then
        rm -f "$TMP_DST" 2>/dev/null || true
    fi
}
trap cleanup_tmp EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [ -n "$ROLLBACK_TAG" ]; then
    case "$ROLLBACK_TAG" in
        *[!A-Za-z0-9._-]*) die "invalid backup tag: $ROLLBACK_TAG" ;;
    esac
    check_no_open_holders
    for d in "${TARGET_DIRS[@]}"; do
        bak="$d/libMoltenVK.dylib.pre-yamvk-$ROLLBACK_TAG.bak"
        [ -f "$bak" ] || die "backup not found: $bak"
        /usr/bin/codesign --verify "$bak" >/dev/null 2>&1 || die "codesign --verify failed on backup $bak"
    done
    for d in "${TARGET_DIRS[@]}"; do
        dst="$d/libMoltenVK.dylib"
        bak="$d/libMoltenVK.dylib.pre-yamvk-$ROLLBACK_TAG.bak"
        bak_sha="$(sha256_of "$bak")" || die "failed hashing $bak"
        if [ "$DRY_RUN" -eq 1 ]; then
            echo "[dry-run] restore $bak -> $dst (sha256=$bak_sha)"
            continue
        fi
        TMP_DST="$(mktemp "$d/.libMoltenVK.dylib.restore.XXXXXX")"
        cp -p "$bak" "$TMP_DST"
        mv -f "$TMP_DST" "$dst"
        TMP_DST=""
        dst_sha="$(sha256_of "$dst")" || die "failed hashing restored $dst"
        [ "$dst_sha" = "$bak_sha" ] || die "SHA-256 mismatch after restoring $dst"
        /usr/bin/codesign --verify "$dst" >/dev/null 2>&1 || die "post-restore codesign --verify failed on $dst"
        echo "restored: $dst (sha256=$dst_sha)"
    done
    exit 0
fi

SRC="$(resolve_src_dylib)" || die "source libMoltenVK.dylib not found; pass --src FILE or set YAMVK_DYLIB / YAMVK_ROOT"
[ -f "$SRC" ] || die "source dylib does not exist: $SRC"

ARCHS="$(/usr/bin/lipo -archs "$SRC" 2>/dev/null)" || die "lipo -archs failed on $SRC"
/usr/bin/codesign --verify "$SRC" >/dev/null 2>&1 || die "codesign --verify failed on $SRC"
SRC_SHA="$(sha256_of "$SRC")" || die "failed computing SHA-256 of $SRC"

for d in "${TARGET_DIRS[@]}"; do
    case "$d" in
        */lib/aarch64) need="arm64" ;;
        */lib/x86_64|*/lib64) need="x86_64" ;;
        *) need="" ;;
    esac
    if [ -n "$need" ]; then
        case " $ARCHS " in
            *" $need "*) ;;
            *) die "source dylib $SRC lacks required '$need' slice for $d (found: $ARCHS)" ;;
        esac
    fi
done

check_no_open_holders

STAMP="$(date +%Y%m%d-%H%M%S)"
echo "Source dylib : $SRC"
echo "Slices       : $ARCHS"
echo "SHA-256      : $SRC_SHA"
echo "CrossOver    : $RESOLVED_ROOT"

for d in "${TARGET_DIRS[@]}"; do
    dst="$d/libMoltenVK.dylib"
    bak="$dst.pre-yamvk-$STAMP.bak"
    if [ "$DRY_RUN" -eq 1 ]; then
        if [ -f "$dst" ]; then
            echo "[dry-run] backup  $dst -> $bak"
        fi
        echo "[dry-run] deploy  $SRC -> $dst"
        continue
    fi
    if [ -f "$dst" ]; then
        cp -p "$dst" "$bak"
        echo "backup   : $bak"
    fi
    TMP_DST="$(mktemp "$d/.libMoltenVK.dylib.deploy.XXXXXX")"
    cp -p "$SRC" "$TMP_DST"
    mv -f "$TMP_DST" "$dst"
    TMP_DST=""
    dst_sha="$(sha256_of "$dst")" || die "failed hashing deployed $dst"
    [ "$dst_sha" = "$SRC_SHA" ] || die "SHA-256 mismatch after copying to $dst"
    /usr/bin/codesign --verify "$dst" >/dev/null 2>&1 || die "post-deploy codesign --verify failed on $dst"
    echo "deployed : $dst (sha256=$dst_sha)"
done

if [ "$DRY_RUN" -eq 0 ]; then
    echo "Done. Rollback tag: $STAMP"
fi
