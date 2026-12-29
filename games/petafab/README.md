# PETAFAB: Bot Invasion

- **Title:** PETAFAB: Bot Invasion (by Sebastian Aaltonen)
- **Steam AppID:** `5354780` *(or standalone)*
- **Status:** Playable Benchmark / QA
- **Graphics API:** Vulkan
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)
- **Portable AI Skill:** [`skills/setup-petafab/SKILL.md`](skills/setup-petafab/SKILL.md)

## Overview

PETAFAB: Bot Invasion is a modern Vulkan workload that heavily exercises descriptor buffers
(`VK_EXT_descriptor_buffer`), bindless argument-buffer resources, indirect compute/graphics
pipelines, and large pipeline shader suites.

In `distal-eng/YamVK`, the features PETAFAB depends on are **enabled by default**:

- **`VK_EXT_descriptor_buffer`** (`MVK_CONFIG_ENABLE_DESCRIPTOR_BUFFER=1` by default)
- **Per-app Seal-Once persistent Metal binary archive cache**
  (`MVK_CONFIG_PERSISTENT_PIPELINE_CACHE=1` by default), accelerating warm-start `VkPipelineCache`
  hydration without requiring manual cache flags
- **Specialized queue families & modern Metal 4.1 residency/argument-buffer paths**

Because these features are active by default in `YamVK`, no extra `MVK_CONFIG_*` overrides are
needed in `cxbottle.env.conf`.

## Setup

1. Ensure universal `libMoltenVK.dylib` from `distal-eng/YamVK` is deployed to CrossOver (see
   [`../../Docs/DEPLOY_TO_CROSSOVER.md`](../../Docs/DEPLOY_TO_CROSSOVER.md)).
2. Stop all running CrossOver Steam and Wine processes cleanly (`--bottle` resolves the Step 4
   `wineserver` binary):

   ```sh
   BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
   bash Docs/tools/stop_game.sh --bottle "$BOTTLE"
   ```

3. Merge the sanitized `[EnvironmentVariables]` profile into your CrossOver bottle:

   ```sh
   python3 Docs/tools/cxbottle_ctl.py \
     --bottle "$BOTTLE" \
     apply-profile games/petafab/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

4. Launch PETAFAB from your CrossOver bottle. On the first run, Metal compiles and seals the
   persistent binary archive; subsequent launches reuse the cached Metal PSOs automatically.

## Troubleshooting

- **Slow first launch vs. fast warm launches:** First launch populates the on-disk persistent Metal
  binary archive cache; allow one full run to finish cleanly before measuring startup latency.
- **Bottle architecture:** Prefer an ARM64 CrossOver bottle on Apple Silicon for lower CPU overhead
  when submitting dense draw/compute command buffers.
