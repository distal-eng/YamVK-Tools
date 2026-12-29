---
name: setup-3dmark
description: Configure a CrossOver bottle for 3DMark Solar Bay Extreme and Steel Nomad on ARM64 or x64 with YamVK, dxgi_warpshim, and run_3dmark.py.
---

# Setup 3DMark (Solar Bay Extreme & Steel Nomad)

Follow this workflow to configure a CrossOver bottle for 3DMark Solar Bay Extreme and Steel Nomad
(Vulkan via `YamVK` and DX12 via Apple D3DMetal) on ARM64 or x64 bottles.

## Prerequisites

- Universal `libMoltenVK.dylib` from `distal-eng/YamVK` deployed to CrossOver (`sh Docs/tools/crossover_paths.sh --check`).
- 3DMark installed via Steam in a CrossOver bottle (e.g., `~/Library/Application Support/CrossOver/Bottles/3DMark`).
- For building `dxgi_warpshim` locally: Homebrew `mingw-w64` (x64) and LLVM `clang`/`llvm-dlltool` + `lld-link` or `rust-lld` (arm64), or prebuilt `dxgi.dll` binaries from `distal-eng/YamVK-Tools` GitHub Releases.
- For ARM64 `run_3dmark.py` runs: an ARM64 or ARM64X `d3dcompiler_47.dll` placed next to `3DMarkSolarBayExtreme.exe` / `3DMarkSteelNomad.exe`.

## Steps

### 1. Stop Any Running 3DMark Processes

```sh
BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/3DMark"
python3 games/3dmark/scripts/run_3dmark.py --bottle-dir "$BOTTLE" --stop-bottle
```

### 2. Apply the Bottle Profile

```sh
python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/3dmark/cxbottle.env.conf --clear-mvk --backup
```

Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

### 3. Build and Stage `dxgi_warpshim` (Required for DX12 Arms)

Build `x64` and `arm64` proxies into a temporary output directory:

```sh
sh games/3dmark/shims/dxgi_warpshim/build.sh --arch all /tmp/dxgi_warpshim_out
```

This writes `/tmp/dxgi_warpshim_out/dxgi.dll` (x64) and `/tmp/dxgi_warpshim_out/arm64/dxgi.dll`
(arm64). Copy the matching-architecture `dxgi.dll` next to each DX12 workload executable inside the
bottle's `drive_c/Program Files (x86)/Steam/steamapps/common/3DMark/dlc/`:

- x64 Solar Bay Extreme: `/tmp/dxgi_warpshim_out/dxgi.dll` -> `solar-bay-extreme-test/windows/bin/x64/dxgi.dll`
- arm64 Solar Bay Extreme: `/tmp/dxgi_warpshim_out/arm64/dxgi.dll` -> `solar-bay-extreme-test/windows/bin/arm64/dxgi.dll`
- x64 Steel Nomad: `/tmp/dxgi_warpshim_out/dxgi.dll` -> `steel-nomad-test/windows/bin/x64/dxgi.dll`
- arm64 Steel Nomad: `/tmp/dxgi_warpshim_out/arm64/dxgi.dll` -> `steel-nomad-test/windows/bin/arm64/dxgi.dll`

Remove `/tmp/dxgi_warpshim_out` once copied.

### 4. Run a Verification Benchmark

```sh
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$BOTTLE" \
  --workload solarbay --api vulkan --preset extreme
```

Results and `run_manifest.json` are written under `./3dmark_results/solarbay/`.
