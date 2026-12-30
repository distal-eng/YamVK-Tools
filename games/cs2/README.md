# Counter-Strike 2

- **Steam AppID:** `730`
- **Status:** Playable (Offline / `-insecure`)
- **Graphics API:** Vulkan (`-vulkan`)
- **Minimum Hardware / OS:** `Apple9` GPU (`M3` / `A17 Pro`+) and `macOS 27+`
- **Profile:** [`cxbottle.env.conf`](cxbottle.env.conf)

> [!CAUTION]
> **Valve Anti-Cheat (VAC) Warning:** Do **not** launch Counter-Strike 2 on VAC-secured servers
> with a custom `libMoltenVK.dylib`. Modifying graphics libraries can trigger a permanent account
> ban. Always include **`-insecure`** in Steam Launch Options and restrict play to strictly offline
> sessions (for example, **Practice** vs. bots).

## Overview

Counter-Strike 2 runs natively on Vulkan via `-vulkan` on top of `YamVK` defaults without GPU
identity spoofing or custom `MVK_CONFIG_*` overrides.

- **Why `"CX_GRAPHICS_BACKEND" = "dxvk"` is required (not `"d3dmetal"`):** Even when launching CS2
  with `-vulkan`, using CrossOver's `d3dmetal` backend triggers a startup crash inside
  `d3dmetal`'s `dxgi.dll`, regardless of whether GPU identity spoofing is enabled. Selecting `dxvk`
  bypasses that `dxgi.dll` path cleanly.
- **No GPU spoofing or subgroup override required:** CS2 automatically adapts to Metal's native
  fragment and compute subgroup stages and emits zero vertex-stage `simd_*` operations on default
  `YamVK` settings (`MVK_CONFIG_SPOOF_SUBGROUP_STAGES` left at default `0`).
- **First-launch and on-demand shader compilation:** Expect ~1–2 minutes of initial pauses on the
  main menu and brief first-encounter hitches as new maps or effects appear while
  `MTLCompilerService` populates `YamVK`'s persistent Metal binary archive cache (see
  [Known Issues](#known-issues)).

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
     apply-profile games/cs2/cxbottle.env.conf \
     --clear-mvk --backup
   ```

   If switching from a GPU-spoofed / DLSS bottle previously configured with another profile, also
   unset non-`MVK_` DLSS/NVAPI overrides left in `[EnvironmentVariables]`:

   ```sh
   python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" unset \
     D3DM_ENABLE_METALFX WINEDLLOVERRIDES DXVK_ENABLE_NVAPI \
     DXVK_NVAPI_ALLOW_OTHER_DRIVERS DXVK_NVAPI_DRIVER_VERSION
   ```

   If the bottle contains a `spoof_identity.sh` `IDENTITY SLOT` block, reset it to real Apple
   hardware identity (only run this when an `IDENTITY SLOT` block is present; `spoof_identity.sh`
   fails closed if none exists):

   ```sh
   bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" none
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk`
   above resets prior `MVK_*` overrides automatically; verify with
   `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

4. In Steam -> **Counter-Strike 2** -> **Properties** -> **General** -> **Launch Options**, add:

   ```text
   -vulkan -insecure
   ```

   For windowed testing or clean console logs, you may optionally append
   `-novid -windowed -w 1280 -h 720`.

5. Launch Counter-Strike 2 from Steam, allow initial shader compilation to settle on the main menu,
   and select **Play -> Practice** to play offline vs. bots.

## Known Issues

- **No upfront startup shader precompilation:** Unlike engines that precompile all shaders behind a
  loading screen, Source 2's Vulkan renderer relies on Steam Shader Pre-Caching (Fossilize) on
  Linux/Steam Deck and `VK_EXT_graphics_pipeline_library` (`GPL`) for fast runtime linking. Under
  Windows Steam in CrossOver, Steam does not perform Fossilize background shader precompilation
  (leaving CS2 with an effectively empty pre-cache database) and `YamVK` does not yet expose
  `VK_EXT_graphics_pipeline_library`, so new maps, weapon/muzzle effects, smokes, and HUD elements
  compile lazily on first sight.
- **Single-threaded draw-time stalls for dynamic `mipLodBias` / reduction samplers:** Although
  Counter-Strike 2 spawns background pipeline compilation threads, on GPUs where sampler
  `mipLodBias` or reduction mode is emulated in shaders (`Apple9`), pipelines that dynamically bind
  those samplers currently compile their sampler-lowering twin synchronously on the render thread on
  first draw (`vkQueueSubmit`). This serializes those first-encounter compilations to a single
  `MTLCompilerService` worker and briefly pauses rendering until each twin finishes.
- **Persistent cache vs. `VkPipelineCache` serialization warnings:** `YamVK`'s persistent Metal
  binary archive cache (`MVK_CONFIG_PERSISTENT_PIPELINE_CACHE=1`, enabled by default) stores
  compiled GPU binaries in immutable archives across restarts, so each first-encounter hitch
  generally happens only once (running a short 1–2 minute offline Practice warmup or map
  fly-through pre-warms most common combat and HUD shaders). Counter-Strike 2's own incremental
  `VkPipelineCache` flushes can still log non-fatal `MTLBinaryArchive` serialization warnings
  (`expecting 'fragment' stage`) and reduce warm-start hits in CS2's own pipeline cache blob due to
  a Metal binary-archive limitation when re-serializing mutable archives whose pipelines share
  vertex shaders; `YamVK`'s persistent disk archive is unaffected and rendering is not blocked.

## Troubleshooting

- **Crash on startup before the main menu:** Confirm `"CX_GRAPHICS_BACKEND" = "dxvk"` (not
  `"d3dmetal"`) is active under `[EnvironmentVariables]` in `cxbottle.conf`, and perform a full
  Steam restart (`cxbottle.conf` is read only at process start).
- **Initial main menu pause or mid-map shader hitches:** Cold `MTLCompilerService` compilation can
  pause presentation for ~1–2 minutes on the first launch and hitch briefly on first sight of new
  map areas or effects while populating `YamVK`'s persistent Metal binary archive cache (see
  [Known Issues](#known-issues)). Warm up a map with a brief offline Practice session before
  playing.
- **Non-fatal driver log warnings:** `Metal does not support disabling primitive restart` and
  occasional `MTLBinaryArchive` serialization warnings (`expecting 'fragment' stage`) may appear in
  driver logs during map loads and do not block rendering.
