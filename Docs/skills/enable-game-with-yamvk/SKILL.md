---
name: enable-game-with-yamvk
description: Configure a CrossOver bottle to run a Vulkan, D3D11, or D3D12 game with distal-eng/YamVK using minimal environment profiles and safe restarts.
---

# Enable a Game with `YamVK` in CrossOver

Use this workflow to configure a CrossOver bottle for a supported or new game using `YamVK`,
keeping `[EnvironmentVariables]` minimal and avoiding common CrossOver bottle pitfalls.

## Safety Warning

Do **not** deploy custom `libMoltenVK.dylib` builds, GPU vendor spoofing, or DLL shims on
VAC-secured or anti-cheat-protected multiplayer servers. For titles with anti-cheat,
use strictly offline or `-insecure` local sessions.

## Steps

### 1. Confirm `YamVK` Deployment and Bottle Architecture

Verify that `libMoltenVK.dylib` is deployed to CrossOver with valid `arm64` and `x86_64` slices:

```sh
sh Docs/tools/crossover_paths.sh --check
```

Prefer an **ARM64 CrossOver bottle** (`"WineArch" = "arm64"`) for best performance on Apple
Silicon. Set `BOTTLE` to your target bottle path:

```sh
BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
```

### 2. Stop Running Processes Before Editing Configuration

CrossOver reads `cxbottle.conf` only at Wine process start. Stop all running Steam and Windows
clients cleanly before making edits:

```sh
bash Docs/tools/stop_game.sh --bottle "$BOTTLE" --sweep
```

### 3. Apply a Title Profile or Minimal Variables

Check whether a curated profile already exists under `games/<slug>/` (`doom-the-dark-ages`,
`3dmark`, `petafab`, `doom-2016`, `doom-eternal`, `half-life-2`, `ezbench`, `cs2`).
Preview and merge its `[EnvironmentVariables]` entries without touching `[Bottle]` metadata:

```sh
python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/<slug>/cxbottle.env.conf --dry-run

python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/<slug>/cxbottle.env.conf --clear-mvk --backup
```

For a new title without a dedicated profile:

- Start with `YamVK` defaults (`WINEMSYNC=1` only; avoid forcing knobs that are already default-on).
- Select `"CX_GRAPHICS_BACKEND" = "d3dmetal"` for D3D12 titles or Vulkan titles using Streamline
  and MetalFX, or `"CX_GRAPHICS_BACKEND" = "dxvk"` for D3D9/D3D11 titles and non-Streamline Vulkan
  titles (where `d3dmetal`'s `dxgi.dll` can interfere at startup).
- Never leave `"MVK_CONFIG_USE_MTLHEAP" = "0"` set on placement-sparse titles.
- Only arm `"MVK_CONFIG_EMULATE_INT64_ATOMICS" = "1"` if the title hard-requires 64-bit buffer
  atomics.

### 4. Optional — One-Time MetalFX / DLSS Install & Config-Only Identity Switching

If a title uses Vulkan DLSS -> MetalFX upscaling, install `YamVK/dlss/` once per bottle (does not
edit `cxbottle.conf`):

```sh
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" --yamvk-dir ../YamVK install-ngx
```

Game profiles (`cxbottle_ctl.py apply-profile --clear-mvk`) already include any required
`MVK_CONFIG_SPOOF_*` keys. To switch identity manually in `cxbottle.conf` (without touching DLLs or
registry overrides):

```sh
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" --init-slot nvidia
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" none
```

Inspect `cxbottle.conf` identity and bottle NGX install state independently at any time:

```sh
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" status
```

### 5. Launch and Verify

Inspect the active bottle environment, then launch CrossOver/Steam fresh:

```sh
python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show
```
