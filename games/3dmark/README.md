# 3DMark — Solar Bay Extreme & Steel Nomad (Steam AppID `223850`)

- **Status:** Playable Benchmarks (Vulkan via `YamVK` and DirectX 12 via Apple D3DMetal)
- **Architectures:** Native **ARM64** CrossOver bottles and **x64** Rosetta bottles
- **Workloads Covered:** **3DMark Solar Bay Extreme** (`extreme`, `extreme-unlimited`, `pipeline`/`inline` RT modes) and **3DMark Steel Nomad** (`gt1`, `gt1-unlimited`, `gt1-light`, `gt1-light-unlimited`)

## 1. Bottle Configuration

Stop any running 3DMark/Wine processes and merge the minimal `[EnvironmentVariables]` profile:

```sh
BOTTLE="$HOME/Library/Application Support/CrossOver/Bottles/3DMark"
python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" \
  apply-profile games/3dmark/cxbottle.env.conf --clear-mvk --backup
```

Make sure no other `MVK_*` flags are set in `[EnvironmentVariables]` (passing `--clear-mvk` above resets prior `MVK_*` overrides automatically; verify with `python3 Docs/tools/cxbottle_ctl.py --bottle "$BOTTLE" show --prefix MVK_`).

## 2. DX12 Setup: App-Local `dxgi_warpshim` (`dxgi.dll`)

3DMark's DirectX 12 workloads call `IDXGIFactory4::EnumWarpAdapter` at startup without checking for
a `NULL` adapter when the runtime reports no WARP device. Place the matching-architecture
app-local `dxgi.dll` proxy next to the benchmark executable:

- **Option A — Official Prebuilt Release Archive:** Download `YamVK-Tools-1.0-dxgi-warpshim.zip` and
  `YamVK-Tools-1.0-SHA256SUMS.txt` from [`distal-eng/YamVK` GitHub Releases](https://github.com/distal-eng/YamVK/releases),
  verify with `shasum -a 256 -c YamVK-Tools-1.0-SHA256SUMS.txt`, and copy `x64/dxgi.dll` or `arm64/dxgi.dll` from
  the extracted archive.
- **Option B — Build From Source:**
  ```sh
  sh games/3dmark/shims/dxgi_warpshim/build.sh --arch all /tmp/dxgi_out
  ```
  Note the local build writes `/tmp/dxgi_out/dxgi.dll` (`x64`) and `/tmp/dxgi_out/arm64/dxgi.dll`
  (`arm64`), whereas the GitHub Release archive arranges them as `x64/dxgi.dll` and `arm64/dxgi.dll`.
  See [`shims/dxgi_warpshim/README.md`](shims/dxgi_warpshim/README.md) for toolchain prerequisites,
  exact DLC install paths, and the `17 U.S.C. § 1201(f)` interoperability notice.

> [!NOTE]
> **ARM64 Prerequisite (`run_3dmark.py`):** Running `3DMarkSolarBayExtreme.exe` or
> `3DMarkSteelNomad.exe` on a native ARM64 bottle via `run_3dmark.py` requires an ARM64 or ARM64X
> `d3dcompiler_47.dll` placed next to the workload `.exe`.

## 3. Running Benchmarks via `scripts/run_3dmark.py`

`games/3dmark/scripts/run_3dmark.py` launches Solar Bay Extreme or Steel Nomad directly inside an
isolated CrossOver Wine environment (auto-detecting `WineArch` from `cxbottle.conf`), parses the
result JSON (`score`, `mean_fps`, `p50`/`p95`/`p99` ms, and per-shot statistics for Solar Bay
Extreme), supports balanced `ABBA` comparisons (Vulkan vs. DX12 or candidate vs. baseline
`libMoltenVK.dylib` with automatic rollback), and defaults outputs to `./3dmark_results/<workload>/`.

### Common Examples

```sh
# Single Vulkan run of Solar Bay Extreme (auto-detects ARM64 vs x64 bottle)
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$HOME/Library/Application Support/CrossOver/Bottles/3DMark" \
  --workload solarbay --api vulkan --preset extreme

# Single Vulkan run of Steel Nomad
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$HOME/Library/Application Support/CrossOver/Bottles/3DMark" \
  --workload steelnomad --api vulkan --preset gt1

# Balanced ABBA benchmark comparing Vulkan (YamVK) vs DX12 (D3DMetal)
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$HOME/Library/Application Support/CrossOver/Bottles/3DMark" \
  --workload solarbay --api both --abba --warmup --runs 2

# Balanced ABBA benchmark comparing two universal libMoltenVK.dylib builds
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$HOME/Library/Application Support/CrossOver/Bottles/3DMark" \
  --workload solarbay --api vulkan \
  --dylib /path/to/candidate/libMoltenVK.dylib \
  --abba-against /path/to/baseline/libMoltenVK.dylib \
  --warmup --runs 2

# Stop running 3DMark bottle processes cleanly
python3 games/3dmark/scripts/run_3dmark.py \
  --bottle-dir "$HOME/Library/Application Support/CrossOver/Bottles/3DMark" \
  --stop-bottle
```

Pass `--cx-root DIR` (or export `CX_ROOT`) if CrossOver is installed in a non-default location, and
`--out-dir DIR` to choose a custom output directory.
