# DOOM Eternal

- **Steam AppID:** `782330`
- **Status:** Playable (Ray Tracing currently disabled — see [Known Issues](#known-issues))
- **Graphics API:** Vulkan (idTech7)
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)

## Overview

DOOM Eternal runs natively on Vulkan via idTech7 on Apple Silicon with `YamVK`.

`MVK_CONFIG_SPOOF_SUBGROUP_STAGES=51` adds the `VERTEX` subgroup-stage bit (`0x33`) required by
idTech7's device check, `MVK_CONFIG_TOLERATE_UNSUPPORTED_FEATURES=1` allows `vkCreateDevice` to
succeed when the engine requests optional Vulkan feature bits not needed for gameplay on Metal,
and the RTX 4090 `MVK_CONFIG_SPOOF_*` keys satisfy `idTechLauncher.exe` vendor validation.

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
     apply-profile games/doom-eternal/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

   `cxbottle.env.conf` already includes the RTX 4090 `IDENTITY SLOT` (`MVK_CONFIG_SPOOF_*`) required
   for `idTechLauncher.exe` vendor validation — no separate `spoof_identity.sh` call or DLL staging
   is needed.

4. Launch DOOM Eternal from Steam. If `idTechLauncher.exe` opens a blank or invisible Electron
   window under CrossOver, add `--in-process-gpu` in Steam -> *DOOM Eternal* -> **Properties ->
   Launch Options** (and you can check **"Skip the Launcher and open DOOM Eternal (Original)"**
   inside the launcher).

## Known Issues

- **Ray Tracing causes a crash:** Enabling **Raytracing** in the in-game **Video** settings menu
  currently causes DOOM Eternal to crash during Vulkan acceleration-structure build submission.
  This is a known issue in `YamVK` 1.0 whose root cause has been identified, and a fix is planned
  for an upcoming release. Keep **Raytracing** set to **Off** in the meantime.
