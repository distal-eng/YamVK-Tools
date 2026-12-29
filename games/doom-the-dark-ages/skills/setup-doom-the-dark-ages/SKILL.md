---
name: setup-doom-the-dark-ages
description: Configure a CrossOver bottle to run DOOM The Dark Ages with distal-eng/YamVK ray tracing and MetalFX DLSS upscaling.
---

# Setup DOOM: The Dark Ages with `YamVK`

Follow these steps to configure a CrossOver bottle for *DOOM: The Dark Ages* (Steam AppID `3017860`)
using the RTX 4090 + `d3dmetal`/MetalFX baseline with zero shader substitutions.

## Prerequisites

- Universal `libMoltenVK.dylib` from `distal-eng/YamVK` deployed to CrossOver (verify with
  `sh Docs/tools/crossover_paths.sh --check`).
- Local `YamVK` checkout with `dlss/` (or extracted release `dlss/{_nvngx.dll,nvngx.dll}`).
- ARM64 CrossOver Steam bottle (recommended for best performance on Apple Silicon).

## Steps

### 1. Stop Steam and Wine Cleanly

Stops all running CrossOver Steam and Wine processes (`--bottle` resolves the Step 4 `wineserver` binary):

```sh
BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/Steam"
bash Docs/tools/stop_game.sh --bottle "$BOTTLE" --sweep
```

### 2. Apply the `[EnvironmentVariables]` Profile

Preview and apply `games/doom-the-dark-ages/cxbottle.env.conf`:

```sh
python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/doom-the-dark-ages/cxbottle.env.conf --dry-run

python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/doom-the-dark-ages/cxbottle.env.conf --clear-mvk --backup
```

Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

### 3. One-Time Per Bottle — Install Dual-API NGX / MetalFX

Step 2 already writes the NVIDIA RTX 4090 `IDENTITY SLOT` into `cxbottle.conf`. Skip this step if
`YamVK/dlss/` is already installed in this bottle (`install-ngx` does not edit `cxbottle.conf`).

Using a sibling `YamVK` checkout:

```sh
bash Docs/tools/spoof_identity.sh \
  --bottle "$BOTTLE" \
  --yamvk-dir ../YamVK \
  install-ngx
```

Or using prebuilt release DLLs:

```sh
bash Docs/tools/spoof_identity.sh \
  --bottle "$BOTTLE" \
  --metalfx-dir /path/to/YamVK-1.0/dlss \
  install-ngx
```

Verify status reports `conf identity : nvidia`, `metalfx ngx : installed`, and
`system32/nvapi64.dll : d3dmetal-shim`:

```sh
bash Docs/tools/spoof_identity.sh --bottle "$BOTTLE" status
```

### 4. Set Steam Launch Options

In Steam, open **DOOM: The Dark Ages -> Properties -> Launch Options** and set:

```text
+r_streamlineLoadReflex 0
```

Launch Steam fresh so the updated `cxbottle.conf` environment takes effect.
