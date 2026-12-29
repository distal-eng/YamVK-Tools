#!/bin/sh
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
#
# Build dxgi_warpshim (dxgi.dll proxy) for x64 (mingw-w64) and/or arm64
# (clang + lld /nodefaultlib), deterministic (PE TimeDateStamp=0, -g0,
# prefix-mapped), -Wall -Wextra -Werror.
# Usage: ./build.sh [--arch x64|arm64|all] [outdir]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ARCH="x64"
if [ "${1:-}" = "--arch" ]; then
  [ $# -ge 2 ] || { echo "build.sh: --arch requires x64|arm64|all" >&2; exit 2; }
  ARCH="$2"
  shift 2
fi
case "${1:-}" in
  -*)
    echo "build.sh: unknown option '$1' (usage: ./build.sh [--arch x64|arm64|all] [outdir])" >&2
    exit 2
    ;;
esac
case "$ARCH" in
  x64|arm64|all) ;;
  *) echo "build.sh: invalid --arch '$ARCH' (expected x64|arm64|all)" >&2; exit 2 ;;
esac
OUT=${1:-"$HERE/build"}
mkdir -p "$OUT"

build_x64() {
  MINGW=""
  for c in x86_64-w64-mingw32-gcc /opt/homebrew/opt/mingw-w64/bin/x86_64-w64-mingw32-gcc /usr/local/opt/mingw-w64/bin/x86_64-w64-mingw32-gcc; do
    MINGW=$(command -v "$c" 2>/dev/null || true)
    [ -n "$MINGW" ] && break
  done
  [ -n "$MINGW" ] || { echo "build.sh: x86_64-w64-mingw32-gcc not found" >&2; exit 1; }
  "$MINGW" -O2 -g0 -ffile-prefix-map="$HERE"=. -fmacro-prefix-map="$HERE"=. \
    -Wall -Wextra -Werror -shared -static-libgcc \
    -o "$OUT/dxgi.dll" "$HERE/dxgi_warpshim.c" "$HERE/dxgi.def" \
    -Wl,--kill-at -Wl,--no-insert-timestamp
  echo "built: $OUT/dxgi.dll"
}

build_arm64() {
  ARM_OUT="$1"
  mkdir -p "$ARM_OUT"

  CLANG=""
  for c in /opt/homebrew/opt/llvm/bin/clang /usr/local/opt/llvm/bin/clang; do
    if [ -x "$c" ]; then
      CLANG="$c"
      break
    fi
  done
  if [ -z "$CLANG" ]; then
    DT_BIN=$(command -v llvm-dlltool 2>/dev/null || true)
    if [ -n "$DT_BIN" ] && [ -x "$(dirname "$DT_BIN")/clang" ]; then
      CLANG="$(dirname "$DT_BIN")/clang"
    fi
  fi
  [ -n "$CLANG" ] || { echo "build.sh: LLVM clang not found" >&2; exit 1; }
  DLLTOOL="$(dirname "$CLANG")/llvm-dlltool"
  [ -x "$DLLTOOL" ] || { echo "build.sh: llvm-dlltool not found next to $CLANG" >&2; exit 1; }

  LLD=""
  LLD_FLAVOR=""
  if c=$(command -v lld-link 2>/dev/null || true); [ -n "$c" ]; then
    LLD="$c"
  else
    for c in \
      /opt/homebrew/opt/lld/bin/lld-link \
      /opt/homebrew/opt/llvm/bin/lld-link \
      /usr/local/opt/lld/bin/lld-link \
      /usr/local/opt/llvm/bin/lld-link; do
      if [ -x "$c" ]; then
        LLD="$c"
        break
      fi
    done
  fi
  if [ -z "$LLD" ]; then
    RUSTUP_DIR="${RUSTUP_HOME:-}"
    if [ -z "$RUSTUP_DIR" ]; then
      for ru in rustup /opt/homebrew/bin/rustup /usr/local/bin/rustup; do
        RU_BIN=$(command -v "$ru" 2>/dev/null || true)
        if [ -n "$RU_BIN" ] && [ -x "$RU_BIN" ]; then
          RUSTUP_DIR=$("$RU_BIN" show home 2>/dev/null || true)
          [ -n "$RUSTUP_DIR" ] && break
        fi
      done
    fi
    if [ -n "$RUSTUP_DIR" ]; then
      for c in "$RUSTUP_DIR"/toolchains/*/lib/rustlib/*/bin/rust-lld; do
        if [ -x "$c" ]; then
          LLD="$c"
          LLD_FLAVOR="-flavor link"
          break
        fi
      done
    fi
  fi
  [ -n "$LLD" ] || { echo "build.sh: lld-link / rust-lld not found" >&2; exit 1; }

  MINGW_INC=""
  for d in /opt/homebrew/opt/mingw-w64/toolchain-x86_64/x86_64-w64-mingw32/include \
           /usr/local/opt/mingw-w64/toolchain-x86_64/x86_64-w64-mingw32/include; do
    if [ -d "$d" ]; then
      MINGW_INC="$d"
      break
    fi
  done
  [ -n "$MINGW_INC" ] || { echo "build.sh: mingw-w64 include headers not found" >&2; exit 1; }

  TMPD=$(mktemp -d /tmp/dxgi_warpshim_arm64.XXXXXX)
  trap 'rm -rf "$TMPD"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  cat > "$TMPD/kernel32.def" << 'EOF'
LIBRARY kernel32.dll
EXPORTS
    CloseHandle
    CreateFileA
    DisableThreadLibraryCalls
    EnterCriticalSection
    FlushInstructionCache
    GetCurrentProcess
    GetCurrentProcessId
    GetLastError
    GetLocalTime
    GetModuleFileNameA
    GetProcAddress
    GetSystemDirectoryW
    InitializeCriticalSection
    LeaveCriticalSection
    LoadLibraryW
    VirtualProtect
    WideCharToMultiByte
    WriteFile
    lstrcatW
EOF
  "$DLLTOOL" -m arm64 -d "$TMPD/kernel32.def" -l "$TMPD/kernel32.lib"
  "$CLANG" --target=aarch64-w64-mingw32 -isystem "$MINGW_INC" \
    -DDXGI_WARPSHIM_NOSTDLIB=1 -O2 -g0 \
    -ffile-prefix-map="$HERE"=. -fmacro-prefix-map="$HERE"=. \
    -Wall -Wextra -Werror \
    -ffreestanding -fno-builtin -fno-stack-protector -mno-outline-atomics \
    -c "$HERE/dxgi_warpshim.c" -o "$TMPD/dxgi_warpshim.obj"
  if [ -n "$LLD_FLAVOR" ]; then
    "$LLD" -flavor link /dll /machine:arm64 /nodefaultlib /entry:DllMain /timestamp:0 \
      /def:"$HERE/dxgi.def" "$TMPD/dxgi_warpshim.obj" "$TMPD/kernel32.lib" /out:"$ARM_OUT/dxgi.dll"
  else
    "$LLD" /dll /machine:arm64 /nodefaultlib /entry:DllMain /timestamp:0 \
      /def:"$HERE/dxgi.def" "$TMPD/dxgi_warpshim.obj" "$TMPD/kernel32.lib" /out:"$ARM_OUT/dxgi.dll"
  fi
  rm -f "$ARM_OUT/dxgi.lib"
  echo "built: $ARM_OUT/dxgi.dll"
}

case "$ARCH" in
  x64) build_x64 ;;
  arm64) build_arm64 "$OUT" ;;
  all)
    build_x64
    build_arm64 "$OUT/arm64"
    ;;
esac
