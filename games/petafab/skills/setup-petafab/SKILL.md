---
name: setup-petafab
description: Configure a CrossOver bottle for PETAFAB Bot Invasion on YamVK defaults without redundant overrides.
---

# Setup PETAFAB: Bot Invasion with YamVK

Use this skill to verify `YamVK` deployment and apply the clean `[EnvironmentVariables]` profile for
PETAFAB: Bot Invasion in a CrossOver bottle on macOS 27+ (`Apple9` GPU or later).

## Prerequisites

- Universal `libMoltenVK.dylib` from `distal-eng/YamVK` deployed to CrossOver (`lib/aarch64` and
  `lib/x86_64`).
- Target CrossOver bottle directory (e.g. `BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"`, preferring an ARM64 bottle).
- PETAFAB installed inside the target bottle.

## Steps

1. Confirm universal `libMoltenVK.dylib` slices are present in CrossOver:

   ```sh
   bash Docs/tools/crossover_paths.sh --check
   ```

2. Stop all running CrossOver Steam and Wine processes cleanly (`--bottle` resolves the Step 4
   `wineserver` binary) before modifying `cxbottle.conf`:

   ```sh
   BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
   bash Docs/tools/stop_game.sh --bottle "$BOTTLE"
   ```

3. Apply the sanitized `[EnvironmentVariables]` profile (preserves all `[Bottle]` metadata and
   reuses `YamVK` defaults including `VK_EXT_descriptor_buffer=1` and
   `MVK_CONFIG_PERSISTENT_PIPELINE_CACHE=1`):

   ```sh
   python3 Docs/tools/cxbottle_ctl.py \
     --bottle "$BOTTLE" \
     apply-profile games/petafab/cxbottle.env.conf \
     --clear-mvk --backup
   ```

4. Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`):

   ```sh
   python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_
   ```

5. Launch PETAFAB inside CrossOver. Allow the first run to complete so `YamVK`'s persistent Metal
   binary archive cache seals cleanly for subsequent warm launches.
