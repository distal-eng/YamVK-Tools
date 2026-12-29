# CrossOver Bottle Configuration (`cxbottle.conf`)

This guide documents how `YamVK` environment variables interact with CrossOver bottle configuration
files (`<bottle>/cxbottle.conf`), operational pitfalls to avoid, and how to apply per-game profiles
safely.

## 1. Per-Game Profiles Are Strictly `[EnvironmentVariables]`

Every profile under `games/<slug>/cxbottle.env.conf` in this repository contains **only** the
`[EnvironmentVariables]` entries required for that title. Never overwrite a live bottle's entire
`cxbottle.conf` with a profile file — doing so would erase `[Bottle]` metadata (`WineArch`,
`Version`, `Timestamp`, `BottleID`) and `[ManagedUpdatePolicy]`.

Instead, apply or inspect environment keys safely with `Docs/tools/cxbottle_ctl.py`:

```sh
# Inspect currently armed MVK_* variables
python3 Docs/tools/cxbottle_ctl.py \
  --bottle "$HOME/Library/Application Support/CrossOver/Bottles/Steam" \
  show --prefix MVK_

# Merge a game profile into [EnvironmentVariables] (dry run first)
python3 Docs/tools/cxbottle_ctl.py \
  --bottle "$HOME/Library/Application Support/CrossOver/Bottles/Steam" \
  apply-profile games/doom-the-dark-ages/cxbottle.env.conf --dry-run

# Apply with automatic backup (pass --clear-mvk to reset prior MVK_* overrides first)
python3 Docs/tools/cxbottle_ctl.py \
  --bottle "$HOME/Library/Application Support/CrossOver/Bottles/Steam" \
  apply-profile games/doom-the-dark-ages/cxbottle.env.conf --clear-mvk --backup
```

## 2. Operational Rules & Pitfalls

### A. `cxbottle.conf` Is Read Only at Process Start

CrossOver reads `[EnvironmentVariables]` when spawning Wine processes. Editing `cxbottle.conf`
while Steam or a game is already running has **zero effect** on active processes. Always perform a
full teardown (`bash Docs/tools/stop_game.sh`) and relaunch after modifying bottle configuration.

### B. Placement-Sparse Warning: Never Leave `MVK_CONFIG_USE_MTLHEAP=0` Set

> [!WARNING]
> **Do NOT set `MVK_CONFIG_USE_MTLHEAP = "0"` during normal gameplay on placement-sparse titles**
> (such as *DOOM: The Dark Ages*).

`YamVK` enables native Metal 4 placement-sparse heaps by default (`MVK_CONFIG_USE_MTLHEAP=1` on
OS 27+ / `Apple9+`). Forcing `MVK_CONFIG_USE_MTLHEAP=0` disables Metal placement heap backing and
breaks or severely degrades placement-sparse workloads. Keep it unset (driver default `1`).

### C. Avoid Forcing Already-Default-On `YamVK` Knobs

The following capabilities are **enabled by default** in `YamVK` and should remain unset in
`cxbottle.conf` unless explicitly testing an A/B override:

- `MVK_CONFIG_FORCE_POSITION_INVARIANT` (default `1`)
- `MVK_CONFIG_EMULATE_SAMPLER_REDUCTION` (default `1` / `WHERE_UNSUPPORTED` on `Apple9`, native on `Apple10+`)
- `MVK_CONFIG_EMULATE_SAMPLER_LOD_BIAS` (default `1` on pre-`Apple10`, native on `Apple10+`)
- `MVK_CONFIG_ENABLE_DESCRIPTOR_BUFFER` (default `1`)
- `MVK_CONFIG_PERSISTENT_PIPELINE_CACHE` (default `1`)
- `MVK_CONFIG_PRESENT_STRICT` and `MVK_CONFIG_PRESENT_LATE` (default `1`)
- `MVK_CONFIG_SPECIALIZED_QUEUE_FAMILIES` (default `1`)
- `MVK_CONFIG_METALFX_UPSCALE_ENABLED` (default `1` on macOS/iOS, respecting `D3DM_ENABLE_METALFX`)

The following two opt-ins remain **permanently default-off (`0`)** in `YamVK` and should be armed
**only** in bottles for titles that explicitly require them:

- `MVK_CONFIG_EMULATE_INT64_ATOMICS = "1"` — Required for *DOOM: The Dark Ages* (64-bit buffer
  atomics in ray-tracing shaders). Feature-gated so titles that do not request
  `shaderBufferInt64Atomics` pay zero runtime cost, but unnecessary in unrelated bottles.
- `MVK_CONFIG_ENABLE_ROBUST_BUFFER_ACCESS = "1"` — Only when debugging or running an application
  that depends on strict software buffer bounds clamping.

### D. CrossOver Upgrades & `cxbottle --convert --winearch arm64` Rewrites

When CrossOver upgrades a bottle or converts architecture (`cxbottle --convert --winearch arm64`):

1. CrossOver rewrites `cxbottle.conf` in place, stripping custom comments (keeping only `=`-bearing
   lines inside `[EnvironmentVariables]`). Back up `cxbottle.conf` before upgrading or converting.
2. Wine's `wine.inf` pass replaces `drive_c/windows/system32/nvapi64.dll` with CrossOver's `~1 KB`
   placeholder stub.
3. Architecture conversion stages updated system DLLs (such as `ntdll.dll` / `xtajit64.dll`) via
   `PendingFileRenameOperations`, requiring **one clean `wineboot.exe` pass followed by a full
   teardown** before re-applying custom settings and re-staging `nvapi64.dll` / `dlss/` via
   `Docs/tools/spoof_identity.sh`.

## 3. Install-Once NGX/MetalFX vs Config-Only GPU Identity Switching

`Docs/tools/spoof_identity.sh` cleanly separates **one-time bottle binary installation** from
**config-only `cxbottle.conf` identity switching**:

```sh
# Inspect cxbottle.conf identity and bottle NGX/nvapi64.dll install state independently
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" status

# One-time per-bottle binary install (does NOT edit cxbottle.conf)
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" --yamvk-dir ../YamVK install-ngx

# Optional one-time removal of NGX DLLs & registry overrides (does NOT edit cxbottle.conf)
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" uninstall-ngx

# Config-only GPU identity switching (NEVER touches DLLs, system.reg, or user.reg)
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" --init-slot nvidia
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" none
```

Key design properties of `spoof_identity.sh`:

- **Zero DLL churn on profile/identity switches:** `install-ngx` and `uninstall-ngx` manage
  `system32/nvapi64.dll`, `dlss/{_nvngx.dll,nvngx.dll}`, `system.reg` `NGXCore`, and `user.reg`
  `DllOverrides` without touching `cxbottle.conf`. Config modes (`nvidia`, `intel`, `amd`, `none`)
  and `cxbottle_ctl.py apply-profile --clear-mvk` update only `cxbottle.conf`, leaving installed
  DLLs and registry overrides untouched.
- **Symlink preservation:** Resolves `cxbottle.conf` via `realpath`, stages edits into a
  same-directory temporary file with matching permissions, validates the staged `IDENTITY SLOT`
  syntax, and atomically renames onto the canonical target.
- **Process safety:** Refuses to run if Steam is active (and `install-ngx` / `uninstall-ngx` also
  require the bottle's `wineserver` to be stopped before mutating registry hives).
- **D3D12 coexistence:** `install-ngx` backs up CrossOver's placeholder `nvngx.dll` to
  `nvngx.dll.cx-stub`, stages CrossOver's real GPTK `nvngx.dll` as `nvngx_d3dmetal.dll`, and
  installs `YamVK/dlss/{_nvngx.dll,nvngx.dll}` so both Vulkan DLSS -> MetalFX and D3D11/D3D12 NGX
  work in the same bottle. `uninstall-ngx` restores the original `nvngx.dll` while preserving
  `system32/nvapi64.dll` for D3D12 titles.
- **RTX 4090 baseline:** The `nvidia` preset arms `MVK_CONFIG_SPOOF_VENDOR_ID=4318`,
  `DEVICE_ID=9860`, `DRIVER_VERSION=2513829888`, `DEVICE_NAME="NVIDIA GeForce RTX 4090"`, and
  `DRIVER_ID=4` (`VK_DRIVER_ID_NVIDIA_PROPRIETARY`). Pair with `"CX_GRAPHICS_BACKEND" = "d3dmetal"`
  and `"D3DM_ENABLE_METALFX" = "1"` on titles using Streamline/MetalFX upscaling.

### Note on Wine `win32u.so` `deviceName` Overwrite

`YamVK` populates `VkPhysicalDeviceProperties::deviceName` from `MVK_CONFIG_SPOOF_DEVICE_NAME`,
which native macOS Vulkan applications observe directly. Inside CrossOver/Wine, however, Wine's
`win32u.so` thunk for `VK_KHR_get_physical_device_properties2` overwrites `deviceName` with the
host Apple Silicon Metal device name after calling MoltenVK, while `vendorID`, `deviceID`,
`driverVersion`, and `driverID` pass through with the spoofed values. This behavior is expected and
does not prevent NVIDIA vendor/driver detection.
