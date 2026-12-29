#!/bin/sh
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
#
# Resolve CrossOver SharedSupport/CrossOver paths and inspect deployed
# libMoltenVK.dylib architecture slices and signatures.

set -eu

CX_ROOT_ARG=""
ACTION="summary"

usage() {
    printf '%s\n' \
        'usage: crossover_paths.sh [--cx-root DIR] [--print-root|--print-targets|--check]' \
        '       crossover_paths.sh -h|--help'
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --cx-root)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "crossover_paths: --cx-root requires a value" >&2; usage >&2; exit 2; }
            CX_ROOT_ARG="$2"
            shift 2
            ;;
        --print-root)
            ACTION="print-root"
            shift
            ;;
        --print-targets)
            ACTION="print-targets"
            shift
            ;;
        --check)
            ACTION="check"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "crossover_paths: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

resolve_cx_root() {
    if [ -n "$CX_ROOT_ARG" ]; then
        printf '%s' "$CX_ROOT_ARG"
        return 0
    fi
    if [ -n "${CX_ROOT:-}" ]; then
        printf '%s' "$CX_ROOT"
        return 0
    fi
    for cx_cand in \
        "${HOME:-}/Applications/CrossOver.app/Contents/SharedSupport/CrossOver" \
        "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"; do
        if [ -n "$cx_cand" ] && [ -d "$cx_cand/lib" ]; then
            printf '%s' "$cx_cand"
            return 0
        fi
    done
    return 1
}

normalize_cx_root() {
    _ncr="$1"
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
[ -d "$RESOLVED_ROOT" ] || die "CrossOver SharedSupport directory not found: $RESOLVED_ROOT"

set --
for rel in "lib/aarch64" "lib/x86_64"; do
    if [ -d "$RESOLVED_ROOT/$rel" ]; then
        set -- "$@" "$RESOLVED_ROOT/$rel/libMoltenVK.dylib"
    fi
done
if [ "$#" -eq 0 ] && [ -d "$RESOLVED_ROOT/lib64" ]; then
    set -- "$RESOLVED_ROOT/lib64/libMoltenVK.dylib"
fi

case "$ACTION" in
    print-root)
        printf '%s\n' "$RESOLVED_ROOT"
        exit 0
        ;;
    print-targets)
        [ "$#" -gt 0 ] || die "no lib/aarch64, lib/x86_64, or lib64 directory found under $RESOLVED_ROOT"
        for t in "$@"; do
            printf '%s\n' "$t"
        done
        exit 0
        ;;
    summary)
        printf 'CX_ROOT=%s\n' "$RESOLVED_ROOT"
        if [ "$#" -eq 0 ]; then
            echo "TARGETS=(none found)"
            exit 1
        fi
        for t in "$@"; do
            printf 'TARGET=%s\n' "$t"
        done
        exit 0
        ;;
    check)
        [ "$#" -gt 0 ] || die "no lib/aarch64, lib/x86_64, or lib64 directory found under $RESOLVED_ROOT"
        echo "CrossOver root : $RESOLVED_ROOT"
        rc=0
        for t in "$@"; do
            echo "--- $t ---"
            if [ ! -f "$t" ]; then
                echo "  status   : MISSING"
                rc=1
                continue
            fi
            archs="$(/usr/bin/lipo -archs "$t" 2>/dev/null || echo "unknown")"
            sha="$(/usr/bin/shasum -a 256 "$t" 2>/dev/null | /usr/bin/awk '{print $1}')" || sha=""
            if /usr/bin/codesign --verify "$t" >/dev/null 2>&1; then
                cs="valid"
            else
                cs="INVALID"
                rc=1
            fi
            echo "  archs    : $archs"
            echo "  codesign : $cs"
            echo "  sha256   : ${sha:-unknown}"
            case "$t" in
                */lib/aarch64/*)
                    case " $archs " in
                        *" arm64 "*) ;;
                        *) echo "  ERROR    : missing arm64 slice for lib/aarch64" >&2; rc=1 ;;
                    esac
                    ;;
                */lib/x86_64/*|*/lib64/*)
                    case " $archs " in
                        *" x86_64 "*) ;;
                        *) echo "  ERROR    : missing x86_64 slice for x64 target" >&2; rc=1 ;;
                    esac
                    ;;
            esac
        done
        exit "$rc"
        ;;
esac
