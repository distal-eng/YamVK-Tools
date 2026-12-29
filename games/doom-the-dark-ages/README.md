# DOOM: The Dark Ages (Steam AppID `3017860`)

- **Status:** Playable with hardware ray tracing and MetalFX DLSS upscaling
- **Graphics API / Backend:** Vulkan (`YamVK`) + `"CX_GRAPHICS_BACKEND" = "d3dmetal"` (for Streamline / `D3DM_ENABLE_METALFX` integration)
- **Recommended Bottle:** Native **ARM64** CrossOver bottle on Apple Silicon (`Apple9` GPU or later, `macOS 27+`)
- **Shader Substitutions:** None required (`YamVK` compiles all shaders natively)

## Quick Setup

1. **Deploy `YamVK` to CrossOver** following [`Docs/DEPLOY_TO_CROSSOVER.md`](../../Docs/DEPLOY_TO_CROSSOVER.md).
2. **Stop Steam and Wine cleanly** before editing bottle files:
   ```sh
   BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
   bash Docs/tools/stop_game.sh --bottle "$BOTTLE" --sweep
   ```
3. **Merge the `[EnvironmentVariables]` profile:**
   ```sh
   python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
     apply-profile games/doom-the-dark-ages/cxbottle.env.conf --clear-mvk --backup
   ```

   Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).
4. **One-time per bottle — Install `YamVK/dlss/` Dual-API NGX / MetalFX** *(step 3 already writes the NVIDIA `MVK_CONFIG_SPOOF_*` keys; skip if already installed in this bottle)*:
   ```sh
   bash Docs/tools/spoof_identity.sh \
     --bottle "$BOTTLE" \
     --yamvk-dir ../YamVK \
     install-ngx
   ```
   *(If you downloaded prebuilt `_nvngx.dll` and `nvngx.dll` from [`distal-eng/YamVK` GitHub Releases](https://github.com/distal-eng/YamVK/releases), pass `--metalfx-dir <extracted>/dlss` instead of `--yamvk-dir`. `install-ngx` does not touch `cxbottle.conf`.)*
5. **Add Steam Launch Option:**
   In Steam -> *DOOM: The Dark Ages* -> **Properties -> Launch Options**, add:
   ```text
   +r_streamlineLoadReflex 0
   ```
   This skips `sl.dlss_g.dll` (DLSS Frame Generation) while loading `sl.dlss.dll` cleanly onto
   `YamVK`'s native MetalFX temporal upscaler.

## Why Each Key Is Set

| Variable | Value | Purpose |
|---|---|---|
| `CX_GRAPHICS_BACKEND` | `d3dmetal` | Orthogonal to Vulkan; exposes Apple GPTK `nvapi64.so` for Streamline discovery and binds `D3DM_ENABLE_METALFX` |
| `D3DM_ENABLE_METALFX` | `1` | Enables MetalFX upscaling (override at runtime with `MVK_CONFIG_METALFX_UPSCALE_ENABLED=0` or `D3DM_ENABLE_METALFX=0`) |
| `MVK_CONFIG_SPOOF_*` | RTX 4090 / `DRIVER_ID=4` | Managed by `spoof_identity.sh`; enables Streamline DLSS discovery and `YamVK`'s spoof-gated `VK_NVX_*` / `VK_NV_mesh_shader` bridge |
| `MVK_CONFIG_SPOOF_SUBGROUP_STAGES` | `51` | Adds the `VERTEX` subgroup stage bit (`0x33`) required by the engine's device check |
| `MVK_CONFIG_TOLERATE_UNSUPPORTED_FEATURES` | `1` | Masks unsupported fixed feature-set requests cleanly during `vkCreateDevice` |
| `MVK_CONFIG_EMULATE_INT64_ATOMICS` | `1` | Required for 64-bit buffer atomics in ray-tracing shaders (permanent opt-in in `YamVK`) |
| `MVK_CONFIG_RETAIN_CB_REFERENCES` | `1` | Retains command-buffer resource references to prevent menu-entry invalid-resource faults |

## Optional: Running Without GPU Vendor Spoofing (`none`)

If you prefer to expose the real Apple GPU identity (`bash Docs/tools/spoof_identity.sh --bottle
"$BOTTLE" none`; this updates only `cxbottle.conf` and leaves any installed DLLs untouched), add the
following two lines to the game's
`drive_c/Program Files (x86)/Steam/steamapps/common/DOOMTheDarkAges/launcherData/base/configs/launcher.cfg`
so the launcher bypasses its vendor allowlist check:

```cfg
rgl_validateVulkan 0
rgl_validateDriver 0
```
