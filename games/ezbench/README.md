# EzBench

- **Steam AppID:** `770170`
- **Status:** Playable Benchmark
- **Graphics API:** Direct3D 11 via `CX_GRAPHICS_BACKEND=dxvk` (DXVK) -> Vulkan (`YamVK`)
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)

## Overview

EzBench exercises `YamVK`'s Geometry-to-Mesh shader conversion (`GSToMeshTransform`) and
fragment-interface harmonization paths when running Direct3D 11 through CrossOver's DXVK -> Vulkan
translation stack.

## Setup

1. Deploy universal `libMoltenVK.dylib` from `distal-eng/YamVK` to CrossOver (see
   [`../../Docs/DEPLOY_TO_CROSSOVER.md`](../../Docs/DEPLOY_TO_CROSSOVER.md)).
2. Stop all running CrossOver Steam and Wine processes cleanly (`--bottle` resolves the Step 4
   `wineserver` binary):

   ```sh
   BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/EzBench"
   bash Docs/tools/stop_game.sh --bottle "$BOTTLE"
   ```

3. Apply the sanitized `[EnvironmentVariables]` profile:

   ```sh
   python3 Docs/tools/cxbottle_ctl.py \
     --bottle "$BOTTLE" \
     apply-profile games/ezbench/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

4. Launch EzBench from Steam.

## Troubleshooting

- **Verify D3D11 routes through DXVK on `YamVK`:** Confirm `"CX_GRAPHICS_BACKEND" = "dxvk"` is
  active under `[EnvironmentVariables]` and that no conflicting graphics backend override is set in
  your bottle.
- **Force DirectX 11 if needed:** If EzBench tries to launch in DirectX 12 instead of DirectX 11,
  add `-dx11` in Steam -> *EzBench* -> **Properties -> Launch Options**.
