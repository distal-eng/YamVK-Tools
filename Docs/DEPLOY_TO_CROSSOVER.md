# Deploying `YamVK` to CrossOver (`arm64` + `x86_64`)

`YamVK` preserves upstream MoltenVK's `libMoltenVK.dylib` ABI and exported Vulkan symbol table so
it can drop straight into CrossOver's `SharedSupport/CrossOver/lib/` directories for both ARM64/FEX
and Rosetta x64 bottles.

## 1. Critical macOS Gatekeeper First-Run Ordering

> [!IMPORTANT]
> **Always launch and approve a freshly installed, unmodified `CrossOver.app` BEFORE replacing
> `libMoltenVK.dylib` or adding custom DLL overlays.**

On macOS, kernel-protected `com.apple.provenance` triggers Gatekeeper sealed-resource validation on
a newly unpacked `.app` bundle even if `com.apple.quarantine` is stripped. Modifying files inside
`CrossOver.app` before its pristine first launch causes `syspolicyd` to fail sealed-resource
verification (`errSecCSBadResource` / `-67054`) and cache a negative evaluation result on those
bundle inodes — causing macOS to report the application as damaged even after reverting the edits.

**Required order on every fresh CrossOver installation or update:**

1. Unzip or install the **pristine, unmodified** `CrossOver.app` into `~/Applications/CrossOver.app`
   (or `/Applications/CrossOver.app`).
2. Launch `CrossOver.app` once from Finder, approve the macOS first-run Gatekeeper prompt, and
   immediately quit (`Cmd+Q`).
3. Only **after** first-run approval completes, back up stock libraries and deploy `YamVK`.

If a bundle was accidentally modified before first launch, discard that copy and unpack a fresh
`CrossOver.app` onto clean inodes.

## 2. Target Directories Inside CrossOver

Modern dual-architecture CrossOver installs expose two architecture-specific library directories
under `$CX_ROOT` (`<CrossOver.app>/Contents/SharedSupport/CrossOver`), with a legacy `lib64/`
fallback on older single-arch layouts:

| Directory under `$CX_ROOT` | Used By | Required `libMoltenVK.dylib` Slice |
|---|---|---|
| `lib/aarch64/libMoltenVK.dylib` | Native ARM64 / FEX CrossOver bottles | `arm64` |
| `lib/x86_64/libMoltenVK.dylib` | Rosetta 2 `x86_64` CrossOver bottles | `x86_64` |
| `lib64/libMoltenVK.dylib` *(legacy fallback)* | Older single-arch CrossOver layouts | `x86_64` |

Inspect detected paths and current slices with `Docs/tools/crossover_paths.sh`:

```sh
sh Docs/tools/crossover_paths.sh --check
```

## 3. Pre-Deployment Checklist

1. **Close CrossOver and all Wine/Steam processes cleanly.** Never overwrite `libMoltenVK.dylib`
   while a running bottle has it mapped. Use `Docs/tools/stop_game.sh` to shut down Windows clients
   in the safe order (Steam first, then remaining Windows clients, letting `wineserver` exit on its
   own):
   ```sh
   bash Docs/tools/stop_game.sh --sweep
   ```
2. **Verify zero open file holders with `lsof`:**
   ```sh
   CX_ROOT="$(sh Docs/tools/crossover_paths.sh --print-root)"
   lsof "$CX_ROOT/lib/aarch64/libMoltenVK.dylib" "$CX_ROOT/lib/x86_64/libMoltenVK.dylib" 2>/dev/null || true
   ```
3. **macOS App Management permission:** On macOS 15+, background or non-interactive processes may
   receive `Operation not permitted` when writing inside `.app` bundles. Run deployment commands from
   an interactive Terminal window with CrossOver closed.

## 4. Deploy Universal `libMoltenVK.dylib` (With Automatic Backup)

Use `Docs/tools/deploy_yamvk_to_crossover.sh` to validate universal slices (`lipo -archs`), verify
the code signature (`codesign --verify`), check `lsof`, back up each existing stock slice, copy
atomically into every detected target directory (`lib/aarch64`, `lib/x86_64`, or `lib64`), and verify
post-copy SHA-256 parity:

```sh
bash Docs/tools/deploy_yamvk_to_crossover.sh \
  --src ../YamVK/Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib
```

If using an official prebuilt archive from
[`distal-eng/YamVK` GitHub Releases](https://github.com/distal-eng/YamVK/releases):

```sh
shasum -a 256 -c SHA256SUMS.txt
unzip YamVK-1.0-macOS-universal.zip -d YamVK-1.0
xattr -dr com.apple.quarantine YamVK-1.0
bash Docs/tools/deploy_yamvk_to_crossover.sh --src YamVK-1.0/libMoltenVK.dylib
```

You can override the target CrossOver install via `--cx-root DIR` or `CX_ROOT=/path/to/SharedSupport/CrossOver`.

### Post-Deploy Verification

```sh
sh Docs/tools/crossover_paths.sh --check
```

Confirm both `lib/aarch64/libMoltenVK.dylib` and `lib/x86_64/libMoltenVK.dylib` report matching
SHA-256 digests, universal `arm64` + `x86_64` slices, and valid signatures.

## 5. Rollback to Stock CrossOver MoltenVK

Every deployment writes timestamped backups next to the target dylib
(`libMoltenVK.dylib.pre-yamvk-<timestamp>.bak`). List available backups and roll back cleanly:

```sh
bash Docs/tools/deploy_yamvk_to_crossover.sh --list-backups
bash Docs/tools/deploy_yamvk_to_crossover.sh --rollback <timestamp>
```

Ensure CrossOver and Wine are fully stopped before rolling back.

## 6. Optional — Install MetalFX / DLSS (`YamVK/dlss/`) Once per Bottle

For Vulkan titles supporting NVIDIA DLSS / Streamline (such as *DOOM: The Dark Ages*), install
`YamVK`'s Dual-API NGX/MetalFX DLLs once per bottle using `Docs/tools/spoof_identity.sh` after
closing Steam and the bottle's `wineserver`:

```sh
# Using a sibling YamVK checkout:
bash Docs/tools/spoof_identity.sh \
  --bottle "$HOME/Library/Application Support/CrossOver/Bottles/Steam" \
  --yamvk-dir ../YamVK \
  install-ngx

# Or using extracted release DLLs from distal-eng/YamVK GitHub Releases:
bash Docs/tools/spoof_identity.sh \
  --bottle "$HOME/Library/Application Support/CrossOver/Bottles/Steam" \
  --metalfx-dir <extracted>/dlss \
  install-ngx
```

`install-ngx` does **not** edit `cxbottle.conf`: it ensures `system32/nvapi64.dll` matches
CrossOver's standalone D3DMetal NVAPI shim, installs `dlss/{_nvngx.dll,nvngx.dll}` alongside
CrossOver's GPTK `nvngx_d3dmetal.dll` (preserving D3D11/D3D12 NGX coexistence), and configures Wine
registry `NGXCore` (`system.reg`) and `DllOverrides` (`user.reg`). Re-run `install-ngx` only to
upgrade DLLs from a newer `YamVK` build or release. Switching game profiles or GPU identity modes
(`nvidia` / `intel` / `amd` / `none`) afterward updates only `cxbottle.conf`. See
[`CXBOTTLE_CONFIGURATION.md`](CXBOTTLE_CONFIGURATION.md) for full details.
