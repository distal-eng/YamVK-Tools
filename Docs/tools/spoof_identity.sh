#!/bin/bash
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
#
# Manage CrossOver bottle GPU identity (config-only cxbottle.conf IDENTITY SLOT)
# separately from one-time binary installation of CrossOver's standalone D3DMetal
# nvapi64.dll shim and YamVK's Dual-API NGX/MetalFX provider (dlss/_nvngx.dll &
# nvngx.dll) with Wine system.reg NGXCore and user.reg DllOverrides.
#
#   Docs/tools/spoof_identity.sh [OPTIONS] {status|install-ngx|uninstall-ngx|none|nvidia|intel|amd}
#
# Options:
#   --bottle DIR      CrossOver bottle directory (default: $CX_BOTTLE_DIR / $CX_BOTTLE_PATH / ~/Library/.../Steam)
#   --conf FILE       Bottle conf path (default: <bottle>/cxbottle.conf)
#   --cx-root DIR     CrossOver app bundle or SharedSupport/CrossOver directory (install-ngx / status)
#   --yamvk-dir DIR   Path to distal-eng/YamVK checkout containing dlss/ (install-ngx only)
#   --metalfx-dir DIR Prebuilt directory containing _nvngx.dll and nvngx.dll (install-ngx only)
#   --metalfx-app EXE Scope user.reg DllOverrides to AppDefaults\<EXE>\DllOverrides (install-ngx only)
#   --init-slot       Insert an empty IDENTITY SLOT into [EnvironmentVariables] if absent (config modes only)
#   -h, --help        Show this usage message
#
# Exit codes: 0 success, 1 operational / fail-closed refusal, 2 CLI usage error.
#
# Install-once vs config-only switching:
#   `install-ngx` ensures system32/nvapi64.dll matches CrossOver's standalone D3DMetal
#   NVAPI shim (backing up cx-stub or dxvk-nvapi, parking syswow64/nvapi.dll, refusing
#   unrecognised DLLs) and stages dlss/{_nvngx.dll,nvngx.dll} + Wine registry entries
#   WITHOUT touching cxbottle.conf. `uninstall-ngx` removes the NGX DLLs and registry
#   overrides WITHOUT touching cxbottle.conf (leaving system32/nvapi64.dll intact for
#   D3D12 titles). `nvidia`, `intel`, `amd`, and `none` update ONLY the IDENTITY SLOT in
#   cxbottle.conf and NEVER touch DLLs, system.reg, or user.reg.
#
# Deliberately uses no here-strings (`<<<`) and no pipes into `grep -q` or `head`
# under `set -euo pipefail`.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

SLOT_BEGIN_PREFIX=';;----- BEGIN spoof_identity.sh IDENTITY SLOT'
SLOT_BEGIN=';;----- BEGIN spoof_identity.sh IDENTITY SLOT (edit via Docs/tools/spoof_identity.sh) -----'
SLOT_END=';;----- END spoof_identity.sh IDENTITY SLOT -----'

usage() {
    printf '%s\n' \
        'usage: spoof_identity.sh [--bottle DIR] [--conf FILE] [--cx-root DIR]' \
        '                         [--yamvk-dir DIR] [--metalfx-dir DIR] [--metalfx-app EXE]' \
        '                         [--init-slot]' \
        '                         {status|install-ngx|uninstall-ngx|none|nvidia|intel|amd}' \
        '       spoof_identity.sh -h|--help'
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

sha256_of() {
    local h
    h="$(/usr/bin/shasum -a 256 "$1" 2>/dev/null)" || return 1
    printf '%s' "${h%% *}"
}

BOTTLE=""
CONF=""
CX_ROOT_VAL=""
YAMVK_DIR=""
HAVE_BOTTLE=0
HAVE_CONF=0
HAVE_CX_ROOT=0
HAVE_YAMVK_DIR=0
METALFX_DIR=""
HAVE_METALFX_DIR=0
METALFX_APP=""
INIT_SLOT=0
MODE=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        --bottle)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            BOTTLE="$2"; HAVE_BOTTLE=1; shift 2 ;;
        --conf)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            CONF="$2"; HAVE_CONF=1; shift 2 ;;
        --cx-root)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            CX_ROOT_VAL="$2"; HAVE_CX_ROOT=1; shift 2 ;;
        --yamvk-dir)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            YAMVK_DIR="$2"; HAVE_YAMVK_DIR=1; shift 2 ;;
        --metalfx-dir)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            METALFX_DIR="$2"; HAVE_METALFX_DIR=1; shift 2 ;;
        --metalfx-app)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "spoof_identity: $1 requires a value" >&2; usage >&2; exit 2; }
            METALFX_APP="$2"; shift 2 ;;
        --init-slot)
            INIT_SLOT=1; shift ;;
        -h|--help)
            usage; exit 0 ;;
        -*)
            echo "spoof_identity: unknown option: $1" >&2; usage >&2; exit 2 ;;
        *)
            if [ -n "$MODE" ]; then
                echo "spoof_identity: unexpected argument: $1" >&2; usage >&2; exit 2
            fi
            MODE="$1"; shift ;;
    esac
done

[ -n "$MODE" ] || MODE="status"
case "$MODE" in
    status|install-ngx|uninstall-ngx|none|nvidia|intel|amd) : ;;
    *) echo "spoof_identity: unknown mode: $MODE" >&2; usage >&2; exit 2 ;;
esac
if [ "$HAVE_YAMVK_DIR" -eq 1 ] && [ "$MODE" != "install-ngx" ]; then
    echo "spoof_identity: --yamvk-dir is valid only with mode 'install-ngx' (got '$MODE')" >&2
    usage >&2
    exit 2
fi
if [ "$HAVE_METALFX_DIR" -eq 1 ] && [ "$MODE" != "install-ngx" ]; then
    echo "spoof_identity: --metalfx-dir is valid only with mode 'install-ngx' (got '$MODE')" >&2
    usage >&2
    exit 2
fi
if [ -n "$METALFX_APP" ]; then
    if [ "$MODE" != "install-ngx" ]; then
        echo "spoof_identity: --metalfx-app is valid only with mode 'install-ngx' (got '$MODE')" >&2
        usage >&2
        exit 2
    fi
    case "$METALFX_APP" in
        .|..|' '*|*' '|*[![:alnum:]._' '-]*)
            echo "spoof_identity: invalid --metalfx-app executable basename: $METALFX_APP" >&2
            usage >&2
            exit 2
            ;;
    esac
fi
if [ "$INIT_SLOT" -eq 1 ]; then
    case "$MODE" in
        none|nvidia|intel|amd) : ;;
        *)
            echo "spoof_identity: --init-slot is valid only with config modes {none|nvidia|intel|amd} (got '$MODE')" >&2
            usage >&2
            exit 2
            ;;
    esac
fi

# ==============================================================================
# Core helpers
# ==============================================================================
STAGE_TMP=""
STAGE_DLL_TMP=""
STAGE_REG_TMP=""
STAGE_USERREG_TMP=""
NVIDIA_TX_ACTIVE=0
NVIDIA_TX_PARKED_WOW64=0
NVIDIA_TX_INSTALLED_DLL=0
NVIDIA_TX_DLL_FROM_MISSING=0
NVIDIA_TX_DLL_BACKUP=""
NVIDIA_TX_DLL_HAD_BACKUP=0
NVIDIA_TX_MFX_ACTIVE=0
NVIDIA_TX_MFX_BAKDIR=""
NVIDIA_TX_MFX_HAD_NVNGX=0
NVIDIA_TX_MFX_HAD_CXSTUB=0
NVIDIA_TX_MFX_HAD_UNVNGX=0
NVIDIA_TX_MFX_HAD_D3DM=0
NVIDIA_TX_MFX_HAD_MANIFEST=0
NVIDIA_TX_MFX_HAD_REGBAK=0
NVIDIA_TX_MFX_HAD_USERREGBAK=0
NVIDIA_TX_MFX_HAD_NGXDIR=0
NVIDIA_TX_MFX_HAD_NVDIR=0
NVIDIA_TX_MFX_HAD_NGX_UNVNGX=0
NVIDIA_TX_MFX_HAD_NGX_NVNGX=0
NVIDIA_TX_MFX_HAD_NGX_D3DM=0
NVIDIA_TX_MFX_HAD_SYSREG=0
NVIDIA_TX_MFX_TOUCHED_REG=0
NVIDIA_TX_MFX_HAD_USERREG=0
NVIDIA_TX_MFX_TOUCHED_USERREG=0
METALFX_SRC_DIR=""

restore_or_remove_tx_file() {
    local had="$1" bak="$2" dst="$3"
    if [ "$had" -eq 1 ]; then
        if [ -f "$bak" ]; then
            cp -p "$bak" "$dst" 2>/dev/null || true
        fi
    else
        rm -f "$dst" 2>/dev/null || true
    fi
}

rollback_nvidia_tx() {
    if [ "${NVIDIA_TX_ACTIVE:-0}" -ne 1 ]; then
        return 0
    fi
    if [ "${NVIDIA_TX_MFX_ACTIVE:-0}" -eq 1 ]; then
        local ngx_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation/NGX"
        local bak="${NVIDIA_TX_MFX_BAKDIR:-}"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_NVNGX:-0}"       "$bak/nvngx.dll"                "$WIN/system32/nvngx.dll"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_CXSTUB:-0}"      "$bak/nvngx.dll.cx-stub"        "$WIN/system32/nvngx.dll.cx-stub"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_UNVNGX:-0}"      "$bak/_nvngx.dll"               "$WIN/system32/_nvngx.dll"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_D3DM:-0}"        "$bak/nvngx_d3dmetal.dll"       "$WIN/system32/nvngx_d3dmetal.dll"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_MANIFEST:-0}"    "$bak/.nvngx_mvk.manifest"      "$WIN/system32/.nvngx_mvk.manifest"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_REGBAK:-0}"      "$bak/.nvngx_mvk.ngxcore.bak"   "$WIN/system32/.nvngx_mvk.ngxcore.bak"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_USERREGBAK:-0}"  "$bak/.nvngx_mvk.userreg.bak"   "$WIN/system32/.nvngx_mvk.userreg.bak"
        if [ "${NVIDIA_TX_MFX_HAD_NGXDIR:-0}" -eq 1 ]; then
            mkdir -p "$ngx_dir" 2>/dev/null || true
        fi
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_NGX_UNVNGX:-0}"  "$bak/ngx__nvngx.dll"           "$ngx_dir/_nvngx.dll"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_NGX_NVNGX:-0}"   "$bak/ngx_nvngx.dll"            "$ngx_dir/nvngx.dll"
        restore_or_remove_tx_file "${NVIDIA_TX_MFX_HAD_NGX_D3DM:-0}"    "$bak/ngx_nvngx_d3dmetal.dll"   "$ngx_dir/nvngx_d3dmetal.dll"
        if [ "${NVIDIA_TX_MFX_HAD_NGXDIR:-0}" -eq 0 ]; then
            rmdir "$ngx_dir" 2>/dev/null || true
        fi
        if [ "${NVIDIA_TX_MFX_HAD_NVDIR:-0}" -eq 0 ]; then
            rmdir "$BOTTLE/drive_c/Program Files/NVIDIA Corporation" 2>/dev/null || true
        fi
        if [ "${NVIDIA_TX_MFX_TOUCHED_REG:-0}" -eq 1 ]; then
            if [ "${NVIDIA_TX_MFX_HAD_SYSREG:-0}" -eq 1 ] && [ -f "$bak/system.reg" ]; then
                cp -p "$bak/system.reg" "$BOTTLE/system.reg" 2>/dev/null || true
            fi
            NVIDIA_TX_MFX_TOUCHED_REG=0
        fi
        if [ "${NVIDIA_TX_MFX_TOUCHED_USERREG:-0}" -eq 1 ]; then
            if [ "${NVIDIA_TX_MFX_HAD_USERREG:-0}" -eq 1 ] && [ -f "$bak/user.reg" ]; then
                cp -p "$bak/user.reg" "$BOTTLE/user.reg" 2>/dev/null || true
            fi
            NVIDIA_TX_MFX_TOUCHED_USERREG=0
        fi
        NVIDIA_TX_MFX_ACTIVE=0
    fi
    if [ "${NVIDIA_TX_INSTALLED_DLL:-0}" -eq 1 ]; then
        if [ "${NVIDIA_TX_DLL_FROM_MISSING:-0}" -eq 1 ]; then
            rm -f "$WIN/system32/nvapi64.dll" 2>/dev/null || true
        elif [ -n "${NVIDIA_TX_DLL_BACKUP:-}" ] && [ -f "$NVIDIA_TX_DLL_BACKUP" ]; then
            if [ "${NVIDIA_TX_DLL_HAD_BACKUP:-0}" -eq 1 ]; then
                cp -p "$NVIDIA_TX_DLL_BACKUP" "$WIN/system32/nvapi64.dll" 2>/dev/null || true
            else
                mv -f "$NVIDIA_TX_DLL_BACKUP" "$WIN/system32/nvapi64.dll" 2>/dev/null || true
            fi
        fi
    elif [ "${NVIDIA_TX_DLL_HAD_BACKUP:-0}" -eq 0 ] && [ -n "${NVIDIA_TX_DLL_BACKUP:-}" ] && [ -f "$NVIDIA_TX_DLL_BACKUP" ]; then
        rm -f "$NVIDIA_TX_DLL_BACKUP" 2>/dev/null || true
    fi
    if [ "${NVIDIA_TX_PARKED_WOW64:-0}" -eq 1 ] && [ -f "$WIN/syswow64/nvapi.dll.dxvk-nvapi" ]; then
        mv -f "$WIN/syswow64/nvapi.dll.dxvk-nvapi" "$WIN/syswow64/nvapi.dll" 2>/dev/null || true
    fi
    NVIDIA_TX_ACTIVE=0
}

cleanup_stage_tmp() {
    rollback_nvidia_tx || true
    if [ -n "${NVIDIA_TX_MFX_BAKDIR:-}" ] && [ -d "$NVIDIA_TX_MFX_BAKDIR" ]; then
        rm -rf "$NVIDIA_TX_MFX_BAKDIR" || true
        NVIDIA_TX_MFX_BAKDIR=""
    fi
    if [ -n "${STAGE_USERREG_TMP:-}" ] && [ -e "$STAGE_USERREG_TMP" ]; then
        rm -f "$STAGE_USERREG_TMP" || true
        STAGE_USERREG_TMP=""
    fi
    if [ -n "${STAGE_REG_TMP:-}" ] && [ -e "$STAGE_REG_TMP" ]; then
        rm -f "$STAGE_REG_TMP" || true
        STAGE_REG_TMP=""
    fi
    if [ -n "${STAGE_DLL_TMP:-}" ] && [ -e "$STAGE_DLL_TMP" ]; then
        rm -f "$STAGE_DLL_TMP" || true
        STAGE_DLL_TMP=""
    fi
    if [ -n "${STAGE_TMP:-}" ] && [ -e "$STAGE_TMP" ]; then
        rm -f "$STAGE_TMP" || true
        STAGE_TMP=""
    fi
}

# Zero-tempfile, zero-pipe Steam process check.
# Wine sets a Windows process's comm to its full Windows path (e.g.
# C:\Program Files (x86)\Steam\steam.exe), so matching trailing backslash +
# basename avoids false positives on CrossOver bottle paths.
require_steam_down() {
    local ps_out="" line="" nrec=0 old_ifs="$IFS"
    ps_out="$(/bin/ps -Ao comm= 2>/dev/null)" || die "failed running /bin/ps to check Steam status (fail closed)"
    if [ -z "$ps_out" ]; then
        die "process snapshot is empty — refusing to assume Steam is stopped (fail closed)"
    fi

    IFS=$'\n'
    set -f
    for line in $ps_out; do
        line="${line%$'\r'}"
        while :; do
            case "$line" in
                *' '|*'	') line="${line%?}" ;;
                *) break ;;
            esac
        done
        if [ -z "$line" ]; then
            continue
        fi
        nrec=$((nrec + 1))
        case "$line" in
            *\\[Ss][Tt][Ee][Aa][Mm].[Ee][Xx][Ee]|*\\[Ss][Tt][Ee][Aa][Mm][Ww][Ee][Bb][Hh][Ee][Ll][Pp][Ee][Rr].[Ee][Xx][Ee])
                IFS="$old_ifs"
                set +f
                die "Steam is running ($line). Bottle env is read at process start — quit Steam fully first."
                ;;
        esac
    done
    IFS="$old_ifs"
    set +f

    if [ "$nrec" -eq 0 ]; then
        die "process snapshot contained no non-blank records — refusing to assume Steam is stopped (fail closed)"
    fi
}

# Per-$BOTTLE live-wineserver check. A wineserver serving a DIFFERENT bottle
# prefix is allowed, while a wineserver serving $BOTTLE (or unreadable cwd/ps) fails closed.
require_bottle_wineserver_down() {
    local ps_out="" devino="" want="" line="" rec="" pid="" comm="" cwd=""
    local c2="" last="" par="" plast="" nrec=0 old_ifs="$IFS"

    [ -d "$BOTTLE" ] || die "bottle directory not found at $BOTTLE (fail closed)"
    devino="$(/usr/bin/stat -f '%Xd-%Xi' "$BOTTLE" 2>/dev/null)" || die "cannot stat $BOTTLE for wineserver check (fail closed)"
    [ -n "$devino" ] || die "cannot stat $BOTTLE for wineserver check (fail closed)"
    want=".wine-$(id -u)/server-$devino"

    ps_out="$(/bin/ps -Ao pid=,comm= 2>/dev/null)" || die "failed running /bin/ps to check wineserver status (fail closed)"
    if [ -z "$ps_out" ]; then
        die "process snapshot is empty — refusing to assume bottle wineserver is stopped (fail closed)"
    fi
    [ -x /usr/sbin/lsof ] || die "/usr/sbin/lsof unavailable to check wineserver cwd (fail closed)"

    IFS=$'\n'
    set -f
    for line in $ps_out; do
        line="${line%$'\r'}"
        while :; do
            case "$line" in
                *' '|*'	') line="${line%?}" ;;
                *) break ;;
            esac
        done
        if [ -z "$line" ]; then
            continue
        fi
        nrec=$((nrec + 1))

        rec="$line"
        while :; do
            case "$rec" in
                ' '*|'	'*) rec="${rec#?}" ;;
                *) break ;;
            esac
        done
        pid=""
        comm="$rec"
        case "$rec" in
            [0-9]*' '*|[0-9]*'	'*)
                pid="${rec%%[[:space:]]*}"
                case "$pid" in
                    *[!0-9]*) pid=""; comm="$rec" ;;
                    *)
                        comm="${rec#"$pid"}"
                        while :; do
                            case "$comm" in
                                ' '*|'	'*) comm="${comm#?}" ;;
                                *) break ;;
                            esac
                        done
                        ;;
                esac
                ;;
        esac

        case "$comm" in
            */wineserver|wineserver|*/wineserver-arm64|wineserver-arm64|*/wineserver-x86|wineserver-x86) : ;;
            *) continue ;;
        esac

        if [ -z "$pid" ]; then
            IFS="$old_ifs"
            set +f
            die "wineserver seen in process snapshot without PID ($comm) — cannot verify bottle cwd (fail closed)"
        fi
        cwd="$(/usr/sbin/lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | /usr/bin/awk '/^n/ && !found { out = substr($0, 2); found = 1 } END { if (found) print out }')" || cwd=""
        if [ -z "$cwd" ]; then
            IFS="$old_ifs"
            set +f
            die "cannot read cwd of wineserver $pid ($comm) — refusing to edit system.reg (fail closed)"
        fi
        c2="${cwd%/}"
        last="${c2##*/}"
        par="${c2%/*}"
        plast="${par##*/}"
        if [ "$plast/$last" = "$want" ]; then
            IFS="$old_ifs"
            set +f
            die "wineserver (pid $pid, $comm) is actively serving this bottle ($cwd) — stop Wine in this bottle before modifying NGX/system.reg"
        fi
    done
    IFS="$old_ifs"
    set +f

    if [ "$nrec" -eq 0 ]; then
        die "process snapshot contained no non-blank records — refusing to assume bottle wineserver is stopped (fail closed)"
    fi
}

# Read an active (uncommented) key value inside [EnvironmentVariables] (last value wins).
conf_env_val() {
    local key="$1"
    /usr/bin/awk -v k="$key" '
        {
            sub(/\r$/, "")
            t = $0
            sub(/^[ \t]+/, "", t)
        }
        t ~ /^\[EnvironmentVariables\]([ \t]*;.*)?$/ { inev = 1; next }
        t ~ /^\[/ { inev = 0; next }
        inev && index(t, "\"" k "\"") == 1 {
            rest = substr(t, length(k) + 3)
            if (rest ~ /^[ \t]*=[ \t]*"/) {
                sub(/^[ \t]*=[ \t]*"/, "", rest)
                sub(/".*$/, "", rest)
                val = rest
            }
        }
        END { if (val != "") print val }' "$CONF"
}

# Which identity do the active (uncommented) conf lines describe?
conf_identity() {
    local vendor
    vendor="$(conf_env_val MVK_CONFIG_SPOOF_VENDOR_ID)"
    case "${vendor:-}" in
        4318)  echo nvidia ;;
        32902) echo intel ;;
        4098)  echo amd ;;
        "")    echo none ;;
        *)     echo "unknown($vendor)" ;;
    esac
}

# Classify system32/nvapi64.dll. When CrossOver's D3DMetal shim is available,
# SHA-256 equality is authoritative; size heuristics classify CrossOver's
# ~1 KB placeholder and ~2 MB dxvk-nvapi.
dll_identity() {
    local live="$WIN/system32/nvapi64.dll" sz h_live h_shim
    if [ ! -f "$live" ]; then
        echo missing
        return
    fi
    sz="$(/usr/bin/stat -L -f %z "$live")"
    if [ -n "${D3DMETAL_NVAPI:-}" ] && [ -f "$D3DMETAL_NVAPI" ]; then
        h_live="$(sha256_of "$live")" || h_live=""
        h_shim="$(sha256_of "$D3DMETAL_NVAPI")" || h_shim=""
        if [ -n "$h_live" ] && [ "$h_live" = "$h_shim" ]; then
            echo d3dmetal-shim
            return
        fi
        if [ "$sz" -lt 10000 ]; then
            echo cx-stub
        elif [ "$sz" -gt 1000000 ]; then
            echo dxvk-nvapi
        else
            echo "unknown(${sz}B)"
        fi
        return
    fi
    if [ "$sz" -gt 1000000 ]; then
        echo dxvk-nvapi
    elif [ "$sz" -gt 100000 ]; then
        echo d3dmetal-shim
    elif [ "$sz" -lt 10000 ]; then
        echo cx-stub
    else
        echo "unknown(${sz}B)"
    fi
}

status() {
    local ci di gb did mfx_env mfx_st active_env
    ci="$(conf_identity)"
    di="$(dll_identity)"
    gb="$(conf_env_val CX_GRAPHICS_BACKEND)"
    [ -n "$gb" ] || gb="unset"
    did="$(conf_env_val MVK_CONFIG_SPOOF_DRIVER_ID)"
    [ -n "$did" ] || did="unset"
    mfx_env="$(conf_env_val D3DM_ENABLE_METALFX)"
    [ -n "$mfx_env" ] || mfx_env="unset"
    if [ -f "$WIN/system32/.nvngx_mvk.manifest" ]; then
        mfx_st="installed"
    else
        mfx_st="not installed"
    fi
    echo "conf identity        : $ci"
    echo "driver id spoof      : $did"
    echo "graphics backend     : $gb"
    echo "D3DM_ENABLE_METALFX  : $mfx_env"
    echo "metalfx ngx          : $mfx_st"
    echo "system32/nvapi64.dll : $di"
    if [ -f "$WIN/syswow64/nvapi.dll" ]; then
        echo "syswow64/nvapi.dll   : present"
    else
        echo "syswow64/nvapi.dll   : absent"
    fi
    echo
    echo "active spoof/dxvk/metalfx env:"
    active_env="$(/usr/bin/awk '{ sub(/\r$/, ""); t = $0; sub(/^[ \t]+/, "", t) } t ~ /^"(MVK_CONFIG_SPOOF|DXVK_|WINEDLLOVERRIDES|D3DM_ENABLE_METALFX)/ { printf "  %d:%s\n", NR, t }' "$CONF")"
    if [ -n "$active_env" ]; then
        printf '%s\n' "$active_env"
    else
        echo "  (none)"
    fi
    echo
    if [ "$ci" = nvidia ] || [ "$ci" = none ] || [ "$ci" = intel ] || [ "$ci" = amd ]; then
        echo "identity (cxbottle.conf): $ci"
        echo "ngx/metalfx (bottle)    : $mfx_st (system32/nvapi64.dll: $di)"
        if [ "$ci" = nvidia ] && [ "$mfx_st" = "not installed" ]; then
            echo "  note: NGX/MetalFX is not installed in this bottle. Titles that only need NVIDIA"
            echo "        vendor detection work without it; for DLSS/MetalFX upscaling run once:"
            echo "        $0 --bottle \"$BOTTLE\" --yamvk-dir ../YamVK install-ngx"
        fi
        if [ "$ci" = nvidia ] && [ "$mfx_st" = "installed" ] && [ "$di" != d3dmetal-shim ]; then
            echo "  note: system32/nvapi64.dll is '$di' (expected d3dmetal-shim); re-run install-ngx if needed."
        fi
        if [ "$mfx_st" = "installed" ] && [ "$gb" != d3dmetal ]; then
            echo "  note: CX_GRAPHICS_BACKEND is '$gb' (not 'd3dmetal'). CrossOver's d3dmetal backend"
            echo "        exposes GPTK nvapi64.so for Streamline and binds D3DM_ENABLE_METALFX=1."
        fi
        if [ "$mfx_st" = "installed" ] && [ "$mfx_env" != "1" ]; then
            echo "  note: D3DM_ENABLE_METALFX is '$mfx_env' (not '1'). Set \"D3DM_ENABLE_METALFX\" = \"1\""
            echo "        in [EnvironmentVariables] so D3DMetal activates MetalFX upscaling."
        fi
        if [ "$ci" = none ]; then
            echo "  note: real Apple GPU identity is active (any installed NGX/NVAPI binaries remain untouched)."
        elif [ "$ci" = intel ] || [ "$ci" = amd ]; then
            echo "  note: $ci identity is active (any installed NGX/NVAPI binaries remain untouched)."
        fi
    else
        echo "WARNING: unknown conf identity: $ci"
    fi
}

# Single source of truth for the managed IDENTITY SLOT presets.
emit_slot() {
    local preset="$1"
    printf '%s\n' "$SLOT_BEGIN"
    case "$preset" in
        none)
            printf '%s\n' ';; identity = none (real Apple GPU identity)'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_VENDOR_ID" = "4318"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_ID" = "9860"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "2513829888"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_NAME" = "NVIDIA GeForce RTX 4090"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_ID" = "4"'
            ;;
        nvidia)
            printf '%s\n' ';; identity = nvidia (NVIDIA GeForce RTX 4090, 0x10de / 0x2684 / 599.88, driverID=4 + DLSS/MetalFX)'
            printf '%s\n' '"MVK_CONFIG_SPOOF_VENDOR_ID" = "4318"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DEVICE_ID" = "9860"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "2513829888"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DEVICE_NAME" = "NVIDIA GeForce RTX 4090"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DRIVER_ID" = "4"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_VENDOR_ID" = "32902"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_ID" = "22176"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "1660520"'
            ;;
        intel)
            printf '%s\n' ';; identity = intel (Intel Arc, 0x8086 / 0x56a0 / 1660520)'
            printf '%s\n' '"MVK_CONFIG_SPOOF_VENDOR_ID" = "32902"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DEVICE_ID" = "22176"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "1660520"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_VENDOR_ID" = "4318"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_ID" = "9860"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "2513829888"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_NAME" = "NVIDIA GeForce RTX 4090"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_ID" = "4"'
            ;;
        amd)
            printf '%s\n' ';; identity = amd (AMD Radeon RX 7900 XTX, 0x1002 / 0x744c / 104882177)'
            printf '%s\n' '"MVK_CONFIG_SPOOF_VENDOR_ID" = "4098"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DEVICE_ID" = "29772"'
            printf '%s\n' '"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "104882177"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_VENDOR_ID" = "4318"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_ID" = "9860"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_VERSION" = "2513829888"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DEVICE_NAME" = "NVIDIA GeForce RTX 4090"'
            printf '%s\n' ';;"MVK_CONFIG_SPOOF_DRIVER_ID" = "4"'
            ;;
        *)
            die "internal error: unknown slot preset: $preset"
            ;;
    esac
    printf '%s\n' "$SLOT_END"
}

# Inline syntax and invariant check on the staged cxbottle.conf before committing.
validate_staged_conf() {
    local staged="$1"
    /usr/bin/awk -v begin_prefix="$SLOT_BEGIN_PREFIX" -v end="$SLOT_END" '
        {
            sub(/\r$/, "")
            t = $0
            sub(/^[ \t]+/, "", t)
            if (t ~ /^\[[^]]+\]([ \t]*;.*)?$/) {
                sec = t
                sub(/^\[/, "", sec)
                sub(/\]([ \t]*;.*)?$/, "", sec)
                cur_sec = tolower(sec)
                if (cur_sec == "environmentvariables") has_env = 1
            }
            if (substr($0, 1, length(begin_prefix)) == begin_prefix && (length($0) == length(begin_prefix) || substr($0, length(begin_prefix) + 1, 1) ~ /[ \t]/)) { nb++; in_slot = 1; b_sec = cur_sec; next }
            if ($0 == end)   { ne++; in_slot = 0; e_sec = cur_sec; next }
            if (in_slot) {
                if (t == "" || substr(t, 1, 1) == ";") next
                if (t !~ /^"MVK_CONFIG_SPOOF_[A-Z0-9_]+"[ \t]*=[ \t]*"[^"]*"[ \t]*$/) {
                    printf "invalid assignment inside IDENTITY SLOT at line %d: %s\n", NR, $0 > "/dev/stderr"
                    bad = 1
                    next
                }
                k = t
                sub(/^"/, "", k)
                sub(/".*$/, "", k)
                if (++seen_k[k] > 1) {
                    printf "duplicate active key %s inside IDENTITY SLOT at line %d\n", k, NR > "/dev/stderr"
                    bad = 1
                }
            } else if (t ~ /^[[:space:]]*;*[[:space:]]*"?MVK_CONFIG_SPOOF_(VENDOR_ID|DEVICE_ID|DRIVER_VERSION|DEVICE_NAME|DRIVER_ID)"?[[:space:]]*=/) {
                printf "stray spoof identity line outside IDENTITY SLOT at line %d: %s\n", NR, $0 > "/dev/stderr"
                bad = 1
            }
        }
        END {
            if (!has_env) {
                print "missing [EnvironmentVariables] section" > "/dev/stderr"
                exit 1
            }
            if (nb != 1 || ne != 1 || b_sec != "environmentvariables" || e_sec != "environmentvariables") {
                printf "malformed IDENTITY SLOT markers (nb=%d ne=%d sec=%s..%s)\n", nb + 0, ne + 0, b_sec, e_sec > "/dev/stderr"
                exit 1
            }
            if (bad) exit 1
        }' "$staged"
}

# Resolve target through any symlink chain (failing closed on dangling links),
# verify IDENTITY SLOT markers + absence of stray identity keys outside the slot,
# stage into a same-directory temp file with matching permissions, and validate
# inline before any mutation of $target or DLLs.
STAGE_TARGET=""
prepare_staged_slot() {
    local preset="$1" target target_dir mode bounds slot_b slot_e

    if [ -L "$CONF" ] && [ ! -e "$CONF" ]; then
        die "dangling symlink at $CONF — refusing to replace symlink"
    fi
    [ -f "$CONF" ] || die "no bottle conf at $CONF"
    target="$(/bin/realpath "$CONF" 2>/dev/null)" || die "cannot resolve realpath of $CONF (fail closed)"
    [ -f "$target" ] || die "resolved conf target is not a regular file: $target"

    bounds="$(/usr/bin/awk -v begin_prefix="$SLOT_BEGIN_PREFIX" -v end="$SLOT_END" -v init_slot="$INIT_SLOT" '
        {
            sub(/\r$/, "")
            lines[NR] = $0
            t = $0
            sub(/^[ \t]+/, "", t)
            if (t ~ /^\[[^]]+\]([ \t]*;.*)?$/) {
                sec = t
                sub(/^\[/, "", sec)
                sub(/\]([ \t]*;.*)?$/, "", sec)
                cur_sec = tolower(sec)
                if (cur_sec == "environmentvariables" && env_start == 0) {
                    env_start = NR
                } else if (env_start > 0 && env_end == 0) {
                    env_end = NR - 1
                }
            }
            if (substr($0, 1, length(begin_prefix)) == begin_prefix && (length($0) == length(begin_prefix) || substr($0, length(begin_prefix) + 1, 1) ~ /[ \t]/)) { nb++; if (b == 0) { b = NR; b_sec = cur_sec } }
            if ($0 == end)   { ne++; if (e == 0) { e = NR; e_sec = cur_sec } }
        }
        END {
            if (env_start > 0 && env_end == 0) env_end = NR
            if (nb == 0 && ne == 0 && init_slot == 1) {
                if (env_start == 0) {
                    print "cannot --init-slot: missing [EnvironmentVariables] section" > "/dev/stderr"
                    exit 1
                }
                stray = 0
                for (i = 1; i <= NR; i++) {
                    if (lines[i] ~ /^[[:space:]]*;*[[:space:]]*"?MVK_CONFIG_SPOOF_(VENDOR_ID|DEVICE_ID|DRIVER_VERSION|DEVICE_NAME|DRIVER_ID)"?[[:space:]]*=/) {
                        printf "stray spoof identity line at line %d (remove before --init-slot): %s\n", i, lines[i] > "/dev/stderr"
                        stray++
                    }
                }
                if (stray > 0) exit 1
                printf "INSERT %d\n", env_end
                exit 0
            }
            if (nb != 1) {
                if (init_slot == 1) {
                    printf "expected exactly 1 IDENTITY SLOT BEGIN marker, found %d (found %d END marker(s))\n", nb + 0, ne + 0 > "/dev/stderr"
                } else {
                    printf "expected exactly 1 IDENTITY SLOT BEGIN marker, found %d (pass --init-slot on a fresh bottle)\n", nb + 0 > "/dev/stderr"
                }
                exit 1
            }
            if (ne != 1) {
                printf "expected exactly 1 IDENTITY SLOT END marker, found %d\n", ne + 0 > "/dev/stderr"
                exit 1
            }
            if (b >= e) {
                printf "IDENTITY SLOT BEGIN (line %d) must precede END (line %d)\n", b, e > "/dev/stderr"
                exit 1
            }
            if (b_sec != "environmentvariables" || e_sec != "environmentvariables") {
                printf "IDENTITY SLOT (lines %d-%d) must lie inside [EnvironmentVariables] (found [%s]..[%s])\n", b, e, b_sec, e_sec > "/dev/stderr"
                exit 1
            }
            stray = 0
            for (i = 1; i <= NR; i++) {
                if (i >= b && i <= e) continue
                if (lines[i] ~ /^[[:space:]]*;*[[:space:]]*"?MVK_CONFIG_SPOOF_(VENDOR_ID|DEVICE_ID|DRIVER_VERSION|DEVICE_NAME|DRIVER_ID)"?[[:space:]]*=/) {
                    printf "stray spoof identity line outside IDENTITY SLOT at line %d: %s\n", i, lines[i] > "/dev/stderr"
                    stray++
                }
            }
            if (stray > 0) exit 1
            printf "%d %d\n", b, e
        }' "$target")" || die "IDENTITY SLOT validation failed on $target (fail closed)"

    target_dir="$(dirname "$target")"
    mode="$(/usr/bin/stat -f %Lp "$target")" || die "cannot read permissions of $target"
    STAGE_TMP="$(mktemp "$target_dir/.cxbottle.conf.spoof.XXXXXX")" || die "cannot create staging file in $target_dir"

    case "$bounds" in
        INSERT\ *)
            local ins_at="${bounds#INSERT }"
            {
                /usr/bin/awk -v n="$ins_at" 'NR <= n { print }' "$target"
                printf '\n'
                emit_slot "$preset"
                /usr/bin/awk -v n="$ins_at" 'NR > n { print }' "$target"
            } > "$STAGE_TMP" || die "failed writing staged conf $STAGE_TMP"
            ;;
        *)
            slot_b="${bounds%% *}"
            slot_e="${bounds##* }"
            {
                /usr/bin/awk -v b="$slot_b" 'NR < b { print }' "$target"
                emit_slot "$preset"
                /usr/bin/awk -v e="$slot_e" 'NR > e { print }' "$target"
            } > "$STAGE_TMP" || die "failed writing staged conf $STAGE_TMP"
            ;;
    esac

    chmod "$mode" "$STAGE_TMP" || die "cannot preserve mode $mode on $STAGE_TMP"

    validate_staged_conf "$STAGE_TMP" || die "staged conf validation failed — refusing to install"

    STAGE_TARGET="$target"
}

commit_staged_slot() {
    mv -f "$STAGE_TMP" "$STAGE_TARGET" || return 1
    STAGE_TMP=""
}

NGX_REG_BEGIN=';;----- BEGIN spoof_identity.sh METALFX NGX SLOT -----'
NGX_REG_END=';;----- END spoof_identity.sh METALFX NGX SLOT -----'

# Self-contained inline PE32/PE32+ export table lister (stdlib struct + sys only).
pe_list_exports() {
    local dll="$1"
    command -v python3 >/dev/null 2>&1 || return 1
    python3 -c 'import struct, sys
with open(sys.argv[1], "rb") as fh:
    d = fh.read()
if len(d) < 64 or d[:2] != b"MZ":
    sys.exit(1)
pe = struct.unpack_from("<I", d, 60)[0]
if pe + 24 > len(d) or d[pe:pe + 4] != b"PE" + bytes(2):
    sys.exit(1)
ns = struct.unpack_from("<H", d, pe + 6)[0]
oh_sz = struct.unpack_from("<H", d, pe + 20)[0]
opt = pe + 24
if oh_sz < 2 or opt + oh_sz > len(d):
    sys.exit(1)
mg = struct.unpack_from("<H", d, opt)[0]
if mg not in (267, 523):
    sys.exit(1)
min_oh = 120 if mg == 523 else 104
if oh_sz < min_oh:
    sys.exit(0)
dd = opt + (112 if mg == 523 else 96)
if struct.unpack_from("<I", d, dd - 4)[0] < 1:
    sys.exit(0)
er, _es = struct.unpack_from("<II", d, dd)
if not er:
    sys.exit(0)
so = opt + oh_sz
if so + 40 * ns > len(d):
    sys.exit(1)
sc = [struct.unpack_from("<IIII", d, so + 40 * i + 8) for i in range(ns)]
def rva_off(r):
    for _vs, va, rs, rp in sc:
        if va <= r < va + rs:
            off = rp + (r - va)
            if 0 <= off < len(d):
                return off
            sys.exit(1)
    sys.exit(1)
e = rva_off(er)
if e + 36 > len(d):
    sys.exit(1)
nn = struct.unpack_from("<I", d, e + 24)[0]
if not nn:
    sys.exit(0)
na = rva_off(struct.unpack_from("<I", d, e + 32)[0])
if na + 4 * nn > len(d):
    sys.exit(1)
nul = bytes(1)
for i in range(nn):
    o = rva_off(struct.unpack_from("<I", d, na + 4 * i)[0])
    end = d.find(nul, o)
    if end == -1:
        sys.exit(1)
    print(d[o:end].decode("ascii", "replace"))
' "$dll" 2>/dev/null
}

# Return 0 if $1 exports NVSDK_NGX_VULKAN_Init (self-forward recursion guard).
dll_exports_vulkan_init() {
    local dll="$1" exps="" nl=$'\n' mz=""
    if [ ! -f "$dll" ] || [ ! -r "$dll" ]; then
        return 1
    fi
    LC_ALL=C IFS= read -r -n 2 mz < "$dll" 2>/dev/null || true
    if [ "$mz" = "MZ" ]; then
        if exps="$(pe_list_exports "$dll")"; then
            case "${nl}${exps}${nl}" in
                *"${nl}NVSDK_NGX_VULKAN_Init${nl}"*) return 0 ;;
                *) return 1 ;;
            esac
        fi
    fi
    if /usr/bin/grep -a -qF 'NVSDK_NGX_VULKAN_Init' "$dll" 2>/dev/null; then
        return 0
    fi
    return 1
}

# Return 0 if $1 is a CrossOver/Wine placeholder DLL stub (< 10,000 B AND either contains
# literal "Wine placeholder DLL" OR is a valid PE with 0 NVSDK_NGX_D3D* exports).
dll_is_wine_placeholder() {
    local dll="$1" sz="" exps="" nl=$'\n' mz=""
    if [ ! -f "$dll" ] || [ ! -r "$dll" ]; then
        return 1
    fi
    sz="$(/usr/bin/stat -L -f %z "$dll" 2>/dev/null)" || return 1
    if [ "$sz" -ge 10000 ]; then
        return 1
    fi
    if /usr/bin/grep -a -qF 'Wine placeholder DLL' "$dll" 2>/dev/null; then
        return 0
    fi
    LC_ALL=C IFS= read -r -n 2 mz < "$dll" 2>/dev/null || true
    if [ "$mz" = "MZ" ]; then
        if exps="$(pe_list_exports "$dll")"; then
            case "${nl}${exps}${nl}" in
                *"${nl}NVSDK_NGX_D3D"*) return 1 ;;
                *) return 0 ;;
            esac
        fi
    fi
    return 1
}

# Validate all MetalFX NGX preconditions BEFORE setting NVIDIA_TX_ACTIVE=1 or mutating files.
validate_metalfx_pre_tx() {
    local mdir="$METALFX_DIR"
    local ngx_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation/NGX"
    local manifest="$WIN/system32/.nvngx_mvk.manifest"
    local sysreg="$BOTTLE/system.reg"
    local d3dm_ngx="${CX_ROOT_VAL:+$CX_ROOT_VAL/lib/apple_gptk/wine/x86_64-windows/nvngx.dll}"
    local src_unvngx="" src_nvngx="" anc="" dlss_dir=""

    require_bottle_wineserver_down

    if [ -z "$mdir" ]; then
        dlss_dir="${YAMVK_DIR:+$YAMVK_DIR/dlss}"
        [ -n "$dlss_dir" ] && [ -d "$dlss_dir" ] \
            || die "YamVK dlss/ directory not found (checked '${dlss_dir:-<unset>}'); pass --yamvk-dir DIR, set YAMVK_ROOT, or pass --metalfx-dir DIR"
        mdir="$dlss_dir/build"
        if [ ! -f "$mdir/_nvngx.dll" ] || [ ! -f "$mdir/nvngx.dll" ]; then
            [ -f "$dlss_dir/build.sh" ] || die "missing $dlss_dir/build.sh and prebuilt DLLs in $mdir"
            /bin/sh "$dlss_dir/build.sh" "$mdir" >/dev/null \
                || die "failed building YamVK dlss into $mdir"
        fi
    fi
    src_unvngx="$mdir/_nvngx.dll"
    src_nvngx="$mdir/nvngx.dll"
    [ -f "$src_unvngx" ] && [ -r "$src_unvngx" ] || die "missing or unreadable $src_unvngx"
    [ -f "$src_nvngx" ] && [ -r "$src_nvngx" ] || die "missing or unreadable $src_nvngx"

    [ -d "$WIN/system32" ] && [ -w "$WIN/system32" ] || die "system32 not writable at $WIN/system32"

    anc="$ngx_dir"
    while [ ! -e "$anc" ]; do
        local parent="${anc%/*}"
        if [ "$parent" = "$anc" ] || [ -z "$parent" ]; then
            break
        fi
        anc="$parent"
    done
    [ -d "$anc" ] && [ -w "$anc" ] || die "NGXCore target path is not writable ($anc)"

    if [ -f "$sysreg" ]; then
        [ -w "$sysreg" ] || die "system.reg is not writable at $sysreg"
        [ -w "$BOTTLE" ] || die "bottle directory is not writable at $BOTTLE (needed for atomic system.reg update)"
    fi
    if [ -f "$BOTTLE/user.reg" ]; then
        [ -w "$BOTTLE/user.reg" ] || die "user.reg is not writable at $BOTTLE/user.reg"
        [ -w "$BOTTLE" ] || die "bottle directory is not writable at $BOTTLE (needed for atomic user.reg update)"
    fi

    if [ ! -f "$manifest" ] && [ -f "$WIN/system32/nvngx.dll" ]; then
        if dll_exports_vulkan_init "$WIN/system32/nvngx.dll"; then
            die "system32/nvngx.dll exports NVSDK_NGX_VULKAN_Init without a manifest — refusing to back it up into nvngx_d3dmetal.dll (self-forward guard)"
        fi
    fi
    if [ -f "$WIN/system32/nvngx_d3dmetal.dll" ]; then
        if dll_exports_vulkan_init "$WIN/system32/nvngx_d3dmetal.dll"; then
            die "existing system32/nvngx_d3dmetal.dll exports NVSDK_NGX_VULKAN_Init — refusing to stage (self-forward guard)"
        fi
    fi
    if { [ ! -f "$WIN/system32/nvngx_d3dmetal.dll" ] || dll_is_wine_placeholder "$WIN/system32/nvngx_d3dmetal.dll"; } && [ -n "$d3dm_ngx" ] && [ -f "$d3dm_ngx" ]; then
        [ -r "$d3dm_ngx" ] || die "GPTK nvngx.dll unreadable at $d3dm_ngx"
        if dll_exports_vulkan_init "$d3dm_ngx"; then
            die "CrossOver GPTK nvngx.dll at $d3dm_ngx exports NVSDK_NGX_VULKAN_Init (self-forward guard)"
        fi
    fi

    METALFX_SRC_DIR="$mdir"
}

snapshot_metalfx_pre_tx() {
    local ngx_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation/NGX"
    local nv_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation"
    local sysreg="$BOTTLE/system.reg"
    local bak=""

    bak="$(mktemp -d "$WIN/system32/.nvngx_mvk.txbak.XXXXXX")" || die "cannot create MetalFX tx backup dir in $WIN/system32"
    NVIDIA_TX_MFX_BAKDIR="$bak"
    NVIDIA_TX_MFX_HAD_NVNGX=0
    NVIDIA_TX_MFX_HAD_CXSTUB=0
    NVIDIA_TX_MFX_HAD_UNVNGX=0
    NVIDIA_TX_MFX_HAD_D3DM=0
    NVIDIA_TX_MFX_HAD_MANIFEST=0
    NVIDIA_TX_MFX_HAD_REGBAK=0
    NVIDIA_TX_MFX_HAD_USERREGBAK=0
    NVIDIA_TX_MFX_HAD_NGXDIR=0
    NVIDIA_TX_MFX_HAD_NVDIR=0
    NVIDIA_TX_MFX_HAD_NGX_UNVNGX=0
    NVIDIA_TX_MFX_HAD_NGX_NVNGX=0
    NVIDIA_TX_MFX_HAD_NGX_D3DM=0
    NVIDIA_TX_MFX_HAD_SYSREG=0
    NVIDIA_TX_MFX_TOUCHED_REG=0
    NVIDIA_TX_MFX_HAD_USERREG=0
    NVIDIA_TX_MFX_TOUCHED_USERREG=0

    if [ -f "$WIN/system32/nvngx.dll" ]; then
        cp -p "$WIN/system32/nvngx.dll" "$bak/nvngx.dll" || die "failed snapshotting system32/nvngx.dll"
        NVIDIA_TX_MFX_HAD_NVNGX=1
    fi
    if [ -f "$WIN/system32/nvngx.dll.cx-stub" ]; then
        cp -p "$WIN/system32/nvngx.dll.cx-stub" "$bak/nvngx.dll.cx-stub" || die "failed snapshotting system32/nvngx.dll.cx-stub"
        NVIDIA_TX_MFX_HAD_CXSTUB=1
    fi
    if [ -f "$WIN/system32/_nvngx.dll" ]; then
        cp -p "$WIN/system32/_nvngx.dll" "$bak/_nvngx.dll" || die "failed snapshotting system32/_nvngx.dll"
        NVIDIA_TX_MFX_HAD_UNVNGX=1
    fi
    if [ -f "$WIN/system32/nvngx_d3dmetal.dll" ]; then
        cp -p "$WIN/system32/nvngx_d3dmetal.dll" "$bak/nvngx_d3dmetal.dll" || die "failed snapshotting system32/nvngx_d3dmetal.dll"
        NVIDIA_TX_MFX_HAD_D3DM=1
    fi
    if [ -f "$WIN/system32/.nvngx_mvk.manifest" ]; then
        cp -p "$WIN/system32/.nvngx_mvk.manifest" "$bak/.nvngx_mvk.manifest" || die "failed snapshotting .nvngx_mvk.manifest"
        NVIDIA_TX_MFX_HAD_MANIFEST=1
    fi
    if [ -f "$WIN/system32/.nvngx_mvk.ngxcore.bak" ]; then
        cp -p "$WIN/system32/.nvngx_mvk.ngxcore.bak" "$bak/.nvngx_mvk.ngxcore.bak" || die "failed snapshotting .nvngx_mvk.ngxcore.bak"
        NVIDIA_TX_MFX_HAD_REGBAK=1
    fi
    if [ -f "$WIN/system32/.nvngx_mvk.userreg.bak" ]; then
        cp -p "$WIN/system32/.nvngx_mvk.userreg.bak" "$bak/.nvngx_mvk.userreg.bak" || die "failed snapshotting .nvngx_mvk.userreg.bak"
        NVIDIA_TX_MFX_HAD_USERREGBAK=1
    fi
    if [ -d "$nv_dir" ]; then NVIDIA_TX_MFX_HAD_NVDIR=1; fi
    if [ -d "$ngx_dir" ]; then
        NVIDIA_TX_MFX_HAD_NGXDIR=1
        if [ -f "$ngx_dir/_nvngx.dll" ]; then
            cp -p "$ngx_dir/_nvngx.dll" "$bak/ngx__nvngx.dll" || die "failed snapshotting NGX/_nvngx.dll"
            NVIDIA_TX_MFX_HAD_NGX_UNVNGX=1
        fi
        if [ -f "$ngx_dir/nvngx.dll" ]; then
            cp -p "$ngx_dir/nvngx.dll" "$bak/ngx_nvngx.dll" || die "failed snapshotting NGX/nvngx.dll"
            NVIDIA_TX_MFX_HAD_NGX_NVNGX=1
        fi
        if [ -f "$ngx_dir/nvngx_d3dmetal.dll" ]; then
            cp -p "$ngx_dir/nvngx_d3dmetal.dll" "$bak/ngx_nvngx_d3dmetal.dll" || die "failed snapshotting NGX/nvngx_d3dmetal.dll"
            NVIDIA_TX_MFX_HAD_NGX_D3DM=1
        fi
    fi
    if [ -f "$sysreg" ]; then
        cp -p "$sysreg" "$bak/system.reg" || die "failed snapshotting system.reg"
        NVIDIA_TX_MFX_HAD_SYSREG=1
    fi
    if [ -f "$BOTTLE/user.reg" ]; then
        cp -p "$BOTTLE/user.reg" "$bak/user.reg" || die "failed snapshotting user.reg"
        NVIDIA_TX_MFX_HAD_USERREG=1
    fi
    NVIDIA_TX_MFX_ACTIVE=1
}

metalfx_userreg_section() {
    if [ -n "$METALFX_APP" ]; then
        printf '%s%s%s' 'Software\\Wine\\AppDefaults\\' "$METALFX_APP" '\\DllOverrides'
    else
        printf '%s' 'Software\\Wine\\DllOverrides'
    fi
}

inspect_userreg_section() {
    local userreg="$1" sec="$2"
    MVK_USERREG_SEC="$sec" /usr/bin/awk '
        BEGIN {
            sec_hdr = "[" tolower(ENVIRON["MVK_USERREG_SEC"]) "]"
            sec_len = length(sec_hdr)
            had = 0; in_sec = 0; orig_u = ""; orig_n = ""
        }
        {
            t = $0
            sub(/^[ \t]+/, "", t)
            tl = tolower(t)
            if (substr(tl, 1, sec_len) == sec_hdr &&
                (length(tl) == sec_len || substr(tl, sec_len + 1, 1) ~ /[ \t\r]/)) {
                had = 1; in_sec = 1; next
            }
            if (in_sec && substr(t, 1, 1) == "[") {
                in_sec = 0
            }
            if (in_sec) {
                if (tl ~ /^"_nvngx"[ \t]*=/) orig_u = $0
                else if (tl ~ /^"nvngx"[ \t]*=/) orig_n = $0
            }
        }
        END {
            printf "SECTION=%s\n", ENVIRON["MVK_USERREG_SEC"]
            printf "HAD_SECTION=%d\n", had
            printf "ORIG_UNVNGX=%s\n", orig_u
            printf "ORIG_NVNGX=%s\n", orig_n
        }
    ' "$userreg"
}

upsert_userreg_overrides() {
    local userreg="$1" sec="$2"
    MVK_USERREG_SEC="$sec" /usr/bin/awk '
        BEGIN {
            sec_raw = ENVIRON["MVK_USERREG_SEC"]
            sec_hdr = "[" tolower(sec_raw) "]"
            sec_len = length(sec_hdr)
            found = 0; in_sec = 0; emitted = 0; nblank = 0
        }
        function flush_blanks(    i) {
            for (i = 1; i <= nblank; i++) print blanks[i]
            nblank = 0
        }
        function emit_keys() {
            if (!emitted) {
                print "\"_nvngx\"=\"native,builtin\""
                print "\"nvngx\"=\"native,builtin\""
                emitted = 1
            }
        }
        {
            t = $0
            sub(/^[ \t]+/, "", t)
            tl = tolower(t)
            if (substr(tl, 1, sec_len) == sec_hdr &&
                (length(tl) == sec_len || substr(tl, sec_len + 1, 1) ~ /[ \t\r]/)) {
                if (in_sec) {
                    emit_keys()
                    flush_blanks()
                }
                found = 1; in_sec = 1
                print
                next
            }
            if (in_sec && substr(t, 1, 1) == "[") {
                emit_keys()
                flush_blanks()
                in_sec = 0
            }
            if (in_sec) {
                if (tl ~ /^"_nvngx"[ \t]*=/ || tl ~ /^"nvngx"[ \t]*=/) {
                    next
                }
                if (t == "" || t == "\r") {
                    blanks[++nblank] = $0
                    next
                }
                flush_blanks()
                print
                next
            }
            print
        }
        END {
            if (in_sec) {
                emit_keys()
                flush_blanks()
            } else if (!found) {
                printf "[%s] 1735000000\n", sec_raw
                print "\"_nvngx\"=\"native,builtin\""
                print "\"nvngx\"=\"native,builtin\""
            }
        }
    ' "$userreg"
}

restore_userreg_overrides() {
    local userreg="$1" sec="$2" had_sec="$3" orig_u="$4" orig_n="$5"
    MVK_USERREG_SEC="$sec" MVK_USERREG_HAD="$had_sec" MVK_USERREG_U="$orig_u" MVK_USERREG_N="$orig_n" /usr/bin/awk '
        BEGIN {
            sec_hdr = "[" tolower(ENVIRON["MVK_USERREG_SEC"]) "]"
            sec_len = length(sec_hdr)
            had_sec = ENVIRON["MVK_USERREG_HAD"] + 0
            orig_u = ENVIRON["MVK_USERREG_U"]
            orig_n = ENVIRON["MVK_USERREG_N"]
            in_sec = 0; restored = 0
            sec_header = ""; nbody = 0; nblank = 0; has_other_kv = 0
        }
        function flush_section(    i) {
            if (had_sec == 0 && !has_other_kv && (restored || (orig_u == "" && orig_n == ""))) {
                # Section was created solely by us and has no remaining keys -> drop cleanly.
            } else {
                print sec_header
                for (i = 1; i <= nbody; i++) print body[i]
                if (!restored) {
                    if (orig_u != "") print orig_u
                    if (orig_n != "") print orig_n
                    restored = 1
                }
                for (i = 1; i <= nblank; i++) print blanks[i]
            }
            in_sec = 0; sec_header = ""; nbody = 0; nblank = 0; has_other_kv = 0
        }
        {
            t = $0
            sub(/^[ \t]+/, "", t)
            tl = tolower(t)
            if (substr(tl, 1, sec_len) == sec_hdr &&
                (length(tl) == sec_len || substr(tl, sec_len + 1, 1) ~ /[ \t\r]/)) {
                if (in_sec) flush_section()
                in_sec = 1
                sec_header = $0
                next
            }
            if (in_sec && substr(t, 1, 1) == "[") {
                flush_section()
            }
            if (in_sec) {
                if (tl ~ /^"_nvngx"[ \t]*=/ || tl ~ /^"nvngx"[ \t]*=/) {
                    next
                }
                if (t == "" || t == "\r") {
                    blanks[++nblank] = $0
                    next
                }
                for (i = 1; i <= nblank; i++) body[++nbody] = blanks[i]
                nblank = 0
                body[++nbody] = $0
                if (substr(t, 1, 1) != ";" && substr(t, 1, 1) != "#") {
                    has_other_kv = 1
                }
                next
            }
            print
        }
        END {
            if (in_sec) flush_section()
        }
    ' "$userreg"
}

restore_userreg_from_bakfile() {
    local userreg="$1" userregbak="$2"
    local bak_sec="" bak_had="1" bak_u="" bak_n="" line="" reg_mode=""
    if [ -f "$userregbak" ]; then
        while IFS= read -r line; do
            case "$line" in
                SECTION=*)     bak_sec="${line#SECTION=}" ;;
                HAD_SECTION=*) bak_had="${line#HAD_SECTION=}" ;;
                ORIG_UNVNGX=*) bak_u="${line#ORIG_UNVNGX=}" ;;
                ORIG_NVNGX=*)  bak_n="${line#ORIG_NVNGX=}" ;;
            esac
        done < "$userregbak"
    fi
    if [ -z "$bak_sec" ]; then
        bak_sec='Software\\Wine\\DllOverrides'
    fi
    if [ -f "$userreg" ]; then
        [ -w "$userreg" ] && [ -w "$BOTTLE" ] || die "cannot update $userreg while restoring MetalFX DllOverrides"
        reg_mode="$(/usr/bin/stat -f %Lp "$userreg")" || reg_mode="644"
        STAGE_USERREG_TMP="$(mktemp "$BOTTLE/.user.reg.ngx.XXXXXX")" || die "cannot stage $userreg"
        restore_userreg_overrides "$userreg" "$bak_sec" "$bak_had" "$bak_u" "$bak_n" > "$STAGE_USERREG_TMP" \
            || die "failed restoring $userreg"
        chmod "$reg_mode" "$STAGE_USERREG_TMP" || true
        NVIDIA_TX_MFX_TOUCHED_USERREG=1
        mv -f "$STAGE_USERREG_TMP" "$userreg" || die "failed committing $userreg"
        STAGE_USERREG_TMP=""
    fi
}

strip_ngxcore_from_sysreg() {
    local sysreg="$1"
    /usr/bin/awk -v b="$NGX_REG_BEGIN" -v e="$NGX_REG_END" '
        BEGIN {
            ngx_hdr = "[software\\\\nvidia corporation\\\\global\\\\ngxcore]"
            ngx_len = length(ngx_hdr)
        }
        $0 == b || $0 == e { next }
        {
            t = $0
            sub(/^[ \t]+/, "", t)
            tl = tolower(t)
            if (substr(tl, 1, ngx_len) == ngx_hdr) {
                skip = 1
                next
            }
            if (skip && substr(t, 1, 1) == "[") {
                skip = 0
            }
            if (!skip) {
                print
            }
        }
    ' "$sysreg"
}

extract_ngxcore_from_sysreg() {
    local sysreg="$1"
    /usr/bin/awk -v b="$NGX_REG_BEGIN" -v e="$NGX_REG_END" '
        BEGIN {
            ngx_hdr = "[software\\\\nvidia corporation\\\\global\\\\ngxcore]"
            ngx_len = length(ngx_hdr)
        }
        $0 == b || $0 == e { next }
        {
            t = $0
            sub(/^[ \t]+/, "", t)
            tl = tolower(t)
            if (substr(tl, 1, ngx_len) == ngx_hdr) {
                keep = 1
                print
                next
            }
            if (keep && substr(t, 1, 1) == "[") {
                keep = 0
            }
            if (keep) {
                print
            }
        }
    ' "$sysreg"
}

stage_metalfx_ngx() {
    local mdir="$METALFX_SRC_DIR"
    local ngx_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation/NGX"
    local manifest="$WIN/system32/.nvngx_mvk.manifest"
    local regbak="$WIN/system32/.nvngx_mvk.ngxcore.bak"
    local userregbak="$WIN/system32/.nvngx_mvk.userreg.bak"
    local sysreg="$BOTTLE/system.reg"
    local userreg="$BOTTLE/user.reg"
    local src_nvngx="$mdir/nvngx.dll" src_unvngx="$mdir/_nvngx.dll"
    local d3dm_ngx="${CX_ROOT_VAL:+$CX_ROOT_VAL/lib/apple_gptk/wine/x86_64-windows/nvngx.dll}"
    local had_manifest=0 had_orig="missing" mvk_sha="" live_sha="" reg_mode="" existing_ngx=""
    local target_usersec="" prev_usersec="" line=""

    mvk_sha="$(sha256_of "$src_nvngx")" || die "cannot hash $src_nvngx"
    if [ -f "$manifest" ]; then
        had_manifest=1
        had_orig="$(cat "$manifest")" || had_orig="missing"
    elif [ -f "$WIN/system32/nvngx.dll" ]; then
        if dll_is_wine_placeholder "$WIN/system32/nvngx.dll"; then
            cp -p "$WIN/system32/nvngx.dll" "$WIN/system32/nvngx.dll.cx-stub" \
                || die "failed backing up Wine placeholder system32/nvngx.dll to nvngx.dll.cx-stub"
            had_orig="cx-stub"
        else
            live_sha="$(sha256_of "$WIN/system32/nvngx.dll")" || live_sha=""
            if [ -n "$live_sha" ] && [ "$live_sha" != "$mvk_sha" ]; then
                cp -p "$WIN/system32/nvngx.dll" "$WIN/system32/nvngx_d3dmetal.dll" \
                    || die "failed backing up stock system32/nvngx.dll to nvngx_d3dmetal.dll"
                had_orig="backup"
            fi
        fi
    fi
    if { [ ! -f "$WIN/system32/nvngx_d3dmetal.dll" ] || dll_is_wine_placeholder "$WIN/system32/nvngx_d3dmetal.dll"; } && [ -n "$d3dm_ngx" ] && [ -f "$d3dm_ngx" ]; then
        cp -p "$d3dm_ngx" "$WIN/system32/nvngx_d3dmetal.dll" || die "failed staging GPTK nvngx_d3dmetal.dll"
    fi

    cp -f "$src_unvngx" "$WIN/system32/_nvngx.dll" || die "failed installing system32/_nvngx.dll"
    cp -f "$src_nvngx" "$WIN/system32/nvngx.dll" || die "failed installing system32/nvngx.dll"
    chmod 644 "$WIN/system32/_nvngx.dll" "$WIN/system32/nvngx.dll" || true

    printf '%s\n' "$had_orig" > "$manifest" || die "failed writing $manifest"

    mkdir -p "$ngx_dir" || die "failed creating $ngx_dir"
    cp -f "$src_unvngx" "$ngx_dir/_nvngx.dll" || die "failed installing NGXCore _nvngx.dll"
    cp -f "$src_nvngx" "$ngx_dir/nvngx.dll" || die "failed installing NGXCore nvngx.dll"
    if [ -f "$WIN/system32/nvngx_d3dmetal.dll" ]; then
        cp -f "$WIN/system32/nvngx_d3dmetal.dll" "$ngx_dir/nvngx_d3dmetal.dll" || true
    fi

    if [ -f "$sysreg" ]; then
        if [ "$had_manifest" -eq 0 ]; then
            existing_ngx="$(extract_ngxcore_from_sysreg "$sysreg")" || die "failed scanning $sysreg for NGXCore"
            if [ -n "$existing_ngx" ]; then
                printf '%s\n' "$existing_ngx" > "$regbak" || die "failed writing $regbak"
            else
                rm -f "$regbak" || true
            fi
        fi

        reg_mode="$(/usr/bin/stat -f %Lp "$sysreg")" || reg_mode="644"
        STAGE_REG_TMP="$(mktemp "$BOTTLE/.system.reg.ngx.XXXXXX")" || die "cannot stage $sysreg"
        {
            strip_ngxcore_from_sysreg "$sysreg"
            printf '%s\n' '[Software\\NVIDIA Corporation\\Global\\NGXCore] 1735000000'
            printf '%s\n' '"FullPath"="C:\\Program Files\\NVIDIA Corporation\\NGX"'
            printf '%s\n' '"Installed"=dword:00000001'
        } > "$STAGE_REG_TMP" || die "failed updating $sysreg"
        chmod "$reg_mode" "$STAGE_REG_TMP" || true
        NVIDIA_TX_MFX_TOUCHED_REG=1
        mv -f "$STAGE_REG_TMP" "$sysreg" || die "failed committing $sysreg"
        STAGE_REG_TMP=""
    fi

    if [ -f "$userreg" ]; then
        target_usersec="$(metalfx_userreg_section)"
        if [ "$had_manifest" -eq 1 ] && [ -f "$userregbak" ]; then
            while IFS= read -r line; do
                case "$line" in
                    SECTION=*) prev_usersec="${line#SECTION=}" ;;
                esac
            done < "$userregbak"
            if [ -n "$prev_usersec" ] && [ "$prev_usersec" != "$target_usersec" ]; then
                restore_userreg_from_bakfile "$userreg" "$userregbak"
                rm -f "$userregbak" || true
                inspect_userreg_section "$userreg" "$target_usersec" > "$userregbak" \
                    || die "failed writing $userregbak"
            fi
        elif [ "$had_manifest" -eq 0 ]; then
            inspect_userreg_section "$userreg" "$target_usersec" > "$userregbak" \
                || die "failed writing $userregbak"
        fi

        reg_mode="$(/usr/bin/stat -f %Lp "$userreg")" || reg_mode="644"
        STAGE_USERREG_TMP="$(mktemp "$BOTTLE/.user.reg.ngx.XXXXXX")" || die "cannot stage $userreg"
        upsert_userreg_overrides "$userreg" "$target_usersec" > "$STAGE_USERREG_TMP" \
            || die "failed updating $userreg"
        chmod "$reg_mode" "$STAGE_USERREG_TMP" || true
        NVIDIA_TX_MFX_TOUCHED_USERREG=1
        mv -f "$STAGE_USERREG_TMP" "$userreg" || die "failed committing $userreg"
        STAGE_USERREG_TMP=""
    fi
}

unstage_metalfx_ngx() {
    local manifest="$WIN/system32/.nvngx_mvk.manifest"
    local regbak="$WIN/system32/.nvngx_mvk.ngxcore.bak"
    local userregbak="$WIN/system32/.nvngx_mvk.userreg.bak"
    local ngx_dir="$BOTTLE/drive_c/Program Files/NVIDIA Corporation/NGX"
    local sysreg="$BOTTLE/system.reg"
    local userreg="$BOTTLE/user.reg"
    local had_manifest=0 had_orig="" reg_mode=""

    if [ -f "$manifest" ]; then
        had_manifest=1
    fi

    if [ "$had_manifest" -eq 1 ] || [ "${NVIDIA_TX_MFX_TOUCHED_REG:-0}" = "1" ]; then
        if [ -f "$sysreg" ]; then
            [ -w "$sysreg" ] && [ -w "$BOTTLE" ] || die "cannot update $sysreg while unstaging MetalFX NGX"
            reg_mode="$(/usr/bin/stat -f %Lp "$sysreg")" || reg_mode="644"
            STAGE_REG_TMP="$(mktemp "$BOTTLE/.system.reg.ngx.XXXXXX")" || die "cannot stage $sysreg"
            {
                strip_ngxcore_from_sysreg "$sysreg"
                if [ -f "$regbak" ]; then
                    cat "$regbak"
                fi
            } > "$STAGE_REG_TMP" || die "failed cleaning $sysreg"
            chmod "$reg_mode" "$STAGE_REG_TMP" || true
            NVIDIA_TX_MFX_TOUCHED_REG=1
            mv -f "$STAGE_REG_TMP" "$sysreg" || die "failed committing $sysreg"
            STAGE_REG_TMP=""
        fi
        rm -f "$regbak" || true
    fi

    if [ "$had_manifest" -eq 1 ] || [ "${NVIDIA_TX_MFX_TOUCHED_USERREG:-0}" = "1" ]; then
        if [ -f "$userreg" ]; then
            restore_userreg_from_bakfile "$userreg" "$userregbak"
        fi
        rm -f "$userregbak" || true
    fi

    if [ "$had_manifest" -eq 1 ]; then
        had_orig="$(cat "$manifest" 2>/dev/null)" || had_orig="missing"
        if [ "$had_orig" = "cx-stub" ] && [ -f "$WIN/system32/nvngx.dll.cx-stub" ]; then
            mv -f "$WIN/system32/nvngx.dll.cx-stub" "$WIN/system32/nvngx.dll" || die "failed restoring Wine placeholder system32/nvngx.dll"
            rm -f "$WIN/system32/nvngx_d3dmetal.dll" || true
        elif [ "$had_orig" = "backup" ] && [ -f "$WIN/system32/nvngx_d3dmetal.dll" ]; then
            mv -f "$WIN/system32/nvngx_d3dmetal.dll" "$WIN/system32/nvngx.dll" || die "failed restoring stock system32/nvngx.dll"
        else
            rm -f "$WIN/system32/nvngx.dll" "$WIN/system32/nvngx_d3dmetal.dll" || true
        fi
        rm -f "$WIN/system32/_nvngx.dll" "$manifest" || true
        if [ -d "$ngx_dir" ]; then
            rm -f "$ngx_dir/_nvngx.dll" "$ngx_dir/nvngx.dll" "$ngx_dir/nvngx_d3dmetal.dll" || true
            rmdir "$ngx_dir" 2>/dev/null || true
            rmdir "$BOTTLE/drive_c/Program Files/NVIDIA Corporation" 2>/dev/null || true
        fi
    fi
}

install_ngx() {
    local di
    require_steam_down
    [ -n "${D3DMETAL_NVAPI:-}" ] && [ -f "$D3DMETAL_NVAPI" ] && [ -r "$D3DMETAL_NVAPI" ] \
        || die "D3DMetal nvapi64.dll not found or unreadable at ${D3DMETAL_NVAPI:-<unset>}; pass --cx-root DIR or set CX_ROOT"

    di="$(dll_identity)"
    case "$di" in
        d3dmetal-shim|cx-stub|dxvk-nvapi|missing) : ;;
        *) die "unrecognised nvapi64.dll in system32 ($di) — refusing to overwrite it blindly" ;;
    esac
    [ -d "$WIN/system32" ] || die "system32 directory not found at $WIN/system32"
    [ -w "$WIN/system32" ] || die "system32 directory is not writable at $WIN/system32"
    if [ -f "$WIN/syswow64/nvapi.dll" ] && [ ! -w "$WIN/syswow64" ]; then
        die "syswow64 directory is not writable at $WIN/syswow64"
    fi

    validate_metalfx_pre_tx

    if [ "$di" != d3dmetal-shim ]; then
        STAGE_DLL_TMP="$(mktemp "$WIN/system32/.nvapi64.dll.spoof.XXXXXX")" || die "cannot create DLL staging file in $WIN/system32"
        cp "$D3DMETAL_NVAPI" "$STAGE_DLL_TMP" || die "failed copying D3DMetal nvapi64.dll from $D3DMETAL_NVAPI"
        chmod 644 "$STAGE_DLL_TMP" || die "failed setting permissions on staged nvapi64.dll"
    fi

    snapshot_metalfx_pre_tx

    NVIDIA_TX_ACTIVE=1
    NVIDIA_TX_PARKED_WOW64=0
    NVIDIA_TX_INSTALLED_DLL=0
    NVIDIA_TX_DLL_FROM_MISSING=0
    NVIDIA_TX_DLL_BACKUP=""
    NVIDIA_TX_DLL_HAD_BACKUP=0

    if [ -f "$WIN/syswow64/nvapi.dll" ]; then
        mv -f "$WIN/syswow64/nvapi.dll" "$WIN/syswow64/nvapi.dll.dxvk-nvapi" || die "failed parking syswow64/nvapi.dll"
        NVIDIA_TX_PARKED_WOW64=1
    fi

    case "$di" in
        d3dmetal-shim) : ;;
        cx-stub)
            NVIDIA_TX_DLL_BACKUP="$WIN/system32/nvapi64.dll.cx-stub"
            if [ -e "$NVIDIA_TX_DLL_BACKUP" ]; then NVIDIA_TX_DLL_HAD_BACKUP=1; fi
            cp -p "$WIN/system32/nvapi64.dll" "$NVIDIA_TX_DLL_BACKUP" || die "failed backing up cx-stub nvapi64.dll"
            mv -f "$STAGE_DLL_TMP" "$WIN/system32/nvapi64.dll" || die "failed installing D3DMetal nvapi64.dll"
            STAGE_DLL_TMP=""
            NVIDIA_TX_INSTALLED_DLL=1
            ;;
        dxvk-nvapi)
            NVIDIA_TX_DLL_BACKUP="$WIN/system32/nvapi64.dll.dxvk-nvapi"
            if [ -e "$NVIDIA_TX_DLL_BACKUP" ]; then NVIDIA_TX_DLL_HAD_BACKUP=1; fi
            cp -p "$WIN/system32/nvapi64.dll" "$NVIDIA_TX_DLL_BACKUP" || die "failed backing up dxvk-nvapi nvapi64.dll"
            mv -f "$STAGE_DLL_TMP" "$WIN/system32/nvapi64.dll" || die "failed installing D3DMetal nvapi64.dll"
            STAGE_DLL_TMP=""
            NVIDIA_TX_INSTALLED_DLL=1
            ;;
        missing)
            mv -f "$STAGE_DLL_TMP" "$WIN/system32/nvapi64.dll" || die "failed installing D3DMetal nvapi64.dll"
            STAGE_DLL_TMP=""
            NVIDIA_TX_INSTALLED_DLL=1
            NVIDIA_TX_DLL_FROM_MISSING=1
            ;;
    esac

    stage_metalfx_ngx

    NVIDIA_TX_ACTIVE=0
    NVIDIA_TX_MFX_ACTIVE=0
    NVIDIA_TX_MFX_TOUCHED_REG=0
    NVIDIA_TX_MFX_TOUCHED_USERREG=0
    if [ -n "${NVIDIA_TX_MFX_BAKDIR:-}" ] && [ -d "$NVIDIA_TX_MFX_BAKDIR" ]; then
        rm -rf "$NVIDIA_TX_MFX_BAKDIR" || true
        NVIDIA_TX_MFX_BAKDIR=""
    fi
    if [ -n "$METALFX_APP" ]; then
        echo "installed MetalFX Dual-API NGX + D3DMetal NVAPI shim (AppDefaults=$METALFX_APP; cxbottle.conf untouched)."
    else
        echo "installed MetalFX Dual-API NGX (_nvngx.dll/nvngx.dll) + D3DMetal NVAPI shim (cxbottle.conf untouched)."
    fi
    if [ -f "$CONF" ]; then
        echo
        status
    fi
}

uninstall_ngx() {
    local manifest="$WIN/system32/.nvngx_mvk.manifest"
    require_steam_down
    if [ ! -f "$manifest" ]; then
        echo "MetalFX Dual-API NGX is not installed (nothing to remove; cxbottle.conf untouched)."
        if [ -f "$CONF" ]; then
            echo
            status
        fi
        return 0
    fi
    require_bottle_wineserver_down
    [ -d "$WIN/system32" ] && [ -w "$WIN/system32" ] \
        || die "system32 not writable at $WIN/system32"
    if [ -f "$BOTTLE/system.reg" ]; then
        [ -w "$BOTTLE/system.reg" ] && [ -w "$BOTTLE" ] \
            || die "cannot update $BOTTLE/system.reg while removing MetalFX NGX"
    fi
    if [ -f "$BOTTLE/user.reg" ]; then
        [ -w "$BOTTLE/user.reg" ] && [ -w "$BOTTLE" ] \
            || die "cannot update $BOTTLE/user.reg while removing MetalFX NGX"
    fi
    unstage_metalfx_ngx
    echo "uninstalled MetalFX Dual-API NGX and registry overrides (system32/nvapi64.dll and cxbottle.conf untouched)."
    if [ -f "$CONF" ]; then
        echo
        status
    fi
}

set_identity() {
    local preset="$1" label="$2"
    require_steam_down
    prepare_staged_slot "$preset"
    commit_staged_slot || die "failed installing staged conf $STAGE_TARGET"
    echo "set cxbottle.conf identity to $label (DLLs and registry untouched)."
    echo
    status
}

# ==============================================================================
# Explicit-path defaults & dispatch
# ==============================================================================
if [ "$HAVE_BOTTLE" -eq 0 ]; then
    if [ -n "${CX_BOTTLE_DIR:-}" ]; then
        BOTTLE="$CX_BOTTLE_DIR"
    elif [ -n "${CX_BOTTLE_PATH:-}" ]; then
        if [ -f "$CX_BOTTLE_PATH/cxbottle.conf" ]; then
            BOTTLE="$CX_BOTTLE_PATH"
        else
            BOTTLE="$CX_BOTTLE_PATH/${CX_BOTTLE:-Steam}"
        fi
    elif [ -n "${HOME:-}" ]; then
        BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/${CX_BOTTLE:-Steam}"
    else
        die "HOME is unset and --bottle was not provided"
    fi
fi
if [ "$HAVE_CONF" -eq 0 ]; then
    CONF="$BOTTLE/cxbottle.conf"
fi
if [ "$HAVE_CX_ROOT" -eq 0 ]; then
    if [ -n "${CX_ROOT:-}" ]; then
        CX_ROOT_VAL="$CX_ROOT"
    else
        for _cx_cand in \
            "${HOME:-}/Applications/CrossOver.app/Contents/SharedSupport/CrossOver" \
            "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"; do
            if [ -n "$_cx_cand" ] && [ -d "$_cx_cand" ]; then
                CX_ROOT_VAL="$_cx_cand"
                break
            fi
        done
        if [ -z "$CX_ROOT_VAL" ]; then
            CX_ROOT_VAL="/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"
        fi
    fi
fi
if [ "$HAVE_YAMVK_DIR" -eq 0 ]; then
    if [ -n "${YAMVK_ROOT:-}" ]; then
        YAMVK_DIR="$YAMVK_ROOT"
    elif [ -d "$REPO/../YamVK/dlss" ]; then
        YAMVK_DIR="$(cd "$REPO/../YamVK" && pwd)"
    fi
fi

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
if [ -n "$CX_ROOT_VAL" ]; then
    CX_ROOT_VAL="$(normalize_cx_root "$CX_ROOT_VAL")"
fi

WIN="$BOTTLE/drive_c/windows"
D3DMETAL_NVAPI="${CX_ROOT_VAL:+$CX_ROOT_VAL/lib/apple_gptk/wine/x86_64-windows/nvapi64.dll}"

trap cleanup_stage_tmp EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

case "$MODE" in
    status)
        if [ -L "$CONF" ] && [ ! -e "$CONF" ]; then
            die "dangling symlink at $CONF"
        fi
        [ -f "$CONF" ] || die "no bottle conf at $CONF"
        status
        ;;
    install-ngx)   install_ngx ;;
    uninstall-ngx) uninstall_ngx ;;
    nvidia)        set_identity nvidia "NVIDIA RTX 4090" ;;
    none)          set_identity none "NO-SPOOF (real Apple)" ;;
    intel)         set_identity intel "Intel Arc" ;;
    amd)           set_identity amd "AMD Radeon RX 7900 XTX" ;;
esac
