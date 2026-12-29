# DOOM (2016)

- **Steam AppID:** `379720`
- **Status:** Playable
- **Graphics API:** Vulkan (`+r_renderAPI 1`)
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)

## Overview

DOOM (2016) on idTech6 requires Vulkan depth-bounds testing (`depthBounds`) to initialize its
Vulkan renderer.

- On **`Apple9`** GPUs, Metal lacks native hardware depth-bounds testing, so
  `MVK_CONFIG_FORCE_DEPTH_BOUNDS=1` must be enabled in `cxbottle.conf` to advertise `depthBounds`
  and skip active narrowing depth-bounds tests cleanly in `YamVK`.
- On **`Apple10+`** GPUs, `YamVK` uses native hardware depth-bounds testing automatically; keeping
  `MVK_CONFIG_FORCE_DEPTH_BOUNDS=1` in the profile remains safe and portable across Apple Silicon
  generations.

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
     apply-profile games/doom-2016/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

4. In Steam -> **DOOM** -> **Properties** -> **General** -> **Launch Options**, add:

   ```text
   +r_renderAPI 1
   ```

   Alternatively, switch **Video -> Advanced -> Graphics API** from OpenGL to **Vulkan** in-game
   and restart.

## Troubleshooting

- **Vulkan option missing or crash during startup on `Apple9`:** Confirm
  `"MVK_CONFIG_FORCE_DEPTH_BOUNDS" = "1"` is present under `[EnvironmentVariables]` in
  `cxbottle.conf`, and perform a full Steam restart (`cxbottle.conf` is read only at process start).
