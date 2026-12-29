---
name: build-and-push-to-crossover
description: Build a universal arm64 and x86_64 libMoltenVK.dylib from distal-eng/YamVK and safely deploy it into CrossOver with backups and verification.
---

# Build and Push `YamVK` to CrossOver

Follow this workflow to build a universal (`arm64` + `x86_64`) Release `libMoltenVK.dylib` from a
local `distal-eng/YamVK` checkout and deploy it into CrossOver's `lib/aarch64` and `lib/x86_64`
directories with automatic backups and slice verification.

## Prerequisites

- Apple Silicon Mac (`Apple9` GPU or later) running `macOS 27` or later with **Xcode 27+**.
- Local checkouts of `YamVK` and `YamVK-Tools` (typically sibling directories).
- `CrossOver.app` installed and **already launched once unmodified** so macOS Gatekeeper has
  approved the pristine application bundle before any library replacement.

## Steps

### 1. Fetch Dependencies and Build Universal `libMoltenVK.dylib`

From the `YamVK` directory (cloned with `git clone -b yamvk https://github.com/distal-eng/YamVK.git`;
if cloning `SPIRV-Cross` separately, also pass `-b yamvk`):

```sh
./fetchDependencies --macos
make macos
```

If you edited `External/SPIRV-Cross` locally, rebuild the `ExternalDependencies-macOS` scheme first
before running `make macos`.

Verify that the resulting library contains both slices and passes signature verification:

```sh
DYLIB="Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib"
/usr/bin/lipo -archs "$DYLIB"
/usr/bin/codesign --verify --verbose=2 "$DYLIB"
```

Confirm both `arm64` and `x86_64` appear in `lipo -archs`.

### 2. Stop CrossOver and Wine Processes Cleanly

From the `YamVK-Tools` directory, stop any running CrossOver/Wine clients cleanly (Steam first,
then remaining Windows clients; never signal `wineserver` while clients exist):

```sh
bash Docs/tools/stop_game.sh --sweep
```

Verify that CrossOver is resolved cleanly and inspect existing slices:

```sh
sh Docs/tools/crossover_paths.sh --check
```

### 3. Preview and Deploy to CrossOver

Run a dry run first, then deploy from an interactive Terminal (macOS 15+ App Management may deny
bundle writes from non-interactive sessions):

```sh
bash Docs/tools/deploy_yamvk_to_crossover.sh \
  --src ../YamVK/Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib \
  --dry-run

bash Docs/tools/deploy_yamvk_to_crossover.sh \
  --src ../YamVK/Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib
```

Record the printed rollback tag (`pre-yamvk-<timestamp>.bak`).

### 4. Verify Deployed Slices

```sh
sh Docs/tools/crossover_paths.sh --check
```

Confirm `lib/aarch64/libMoltenVK.dylib` and `lib/x86_64/libMoltenVK.dylib` report matching SHA-256
digests, both `arm64` and `x86_64` slices, and `codesign : valid`.

### 5. Rollback (If Needed)

Close CrossOver and Wine processes, then restore a previous backup tag:

```sh
bash Docs/tools/stop_game.sh --sweep
bash Docs/tools/deploy_yamvk_to_crossover.sh --list-backups
bash Docs/tools/deploy_yamvk_to_crossover.sh --rollback <timestamp>
```
