# Half-Life 2

- **Steam AppID:** `220`
- **Status:** Playable
- **Graphics API:** Direct3D 9 via DXVK (`CX_GRAPHICS_BACKEND=dxvk`) -> Vulkan (`YamVK`)
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)

## Overview

Half-Life 2 runs through CrossOver's **DXVK** D3D9-to-Vulkan backend on top of `YamVK`, exercising
`YamVK`'s geometry-shader translation, transform-feedback (`VK_EXT_transform_feedback`), and legacy
dithering / render-state compatibility paths.

## Setup

1. Deploy universal `libMoltenVK.dylib` from `distal-eng/YamVK` to CrossOver (see
   [`../../Docs/DEPLOY_TO_CROSSOVER.md`](../../Docs/DEPLOY_TO_CROSSOVER.md)).
2. Stop all running CrossOver Steam and Wine processes cleanly (`--bottle` resolves the Step 4
   `wineserver` binary):

   ```sh
   BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
   bash Docs/tools/stop_game.sh --bottle "$BOTTLE"
   ```

3. Apply the sanitized `[EnvironmentVariables]` profile:

   ```sh
   python3 Docs/tools/cxbottle_ctl.py \
     --bottle "$BOTTLE" \
     apply-profile games/half-life-2/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

4. Launch Half-Life 2 from Steam.

## Notes

- **Backend selection:** Setting `"CX_GRAPHICS_BACKEND" = "dxvk"` routes Direct3D 9 (`d3d9.dll`)
  through DXVK onto `YamVK` rather than CrossOver's default WineD3D or D3DMetal paths.
- **Zero extra `MVK_CONFIG_*` knobs needed:** All required Vulkan extensions and shader transforms
  are active by default in `YamVK`.
