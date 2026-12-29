# Building `distal-eng/YamVK` and `SPIRV-Cross`

This guide covers building a universal (`arm64` + `x86_64`) Release `libMoltenVK.dylib` from
[`distal-eng/YamVK`](https://github.com/distal-eng/YamVK) (and its paired
[`distal-eng/SPIRV-Cross`](https://github.com/distal-eng/SPIRV-Cross) shader compiler) on Apple
Silicon for drop-in deployment into CrossOver.

## Prerequisites

- **Hardware:** Apple Silicon Mac with an `Apple9` GPU or later (`M3` / `A17 Pro` architecture and
  newer).
- **OS & Toolchain:** `macOS 27` or later and **Xcode 27+** with Command Line Tools installed
  (`xcode-select -p` pointing to Xcode 27).
- **Optional (for CMake builds):** `cmake` and `ninja` (e.g., via Homebrew).
- **Optional (for Vulkan DLSS -> MetalFX `dlss/` PE DLLs):** Homebrew `mingw-w64`
  (`x86_64-w64-mingw32-gcc`) and `python3`.

## 1. Clone `YamVK` (and Companion `YamVK-Tools`)

Keep `YamVK` and `YamVK-Tools` as sibling directories so helper scripts such as
`Docs/tools/deploy_yamvk_to_crossover.sh` and `Docs/tools/spoof_identity.sh` can locate `YamVK`
automatically:

```sh
git clone -b yamvk https://github.com/distal-eng/YamVK.git
git clone https://github.com/distal-eng/YamVK-Tools.git
```

## 2. Fetch External Dependencies

Inside the `YamVK` checkout, run `./fetchDependencies --macos`. This checks out the pinned Khronos
headers/tools and [`distal-eng/SPIRV-Cross`](https://github.com/distal-eng/SPIRV-Cross) at the exact
40-character commit SHA recorded in `ExternalRevisions/SPIRV-Cross_repo_revision`:

```sh
cd YamVK
./fetchDependencies --macos
```

### Offline / Local `SPIRV-Cross` Clone Override

If you maintain a local clone of `distal-eng/SPIRV-Cross` (for example at `../SPIRV-Cross`, cloned
with `git clone -b yamvk https://github.com/distal-eng/SPIRV-Cross.git`), point
`fetchDependencies` at it without mutating your local clone by using `GIT_CONFIG_COUNT=2`:

```sh
SC_LOCAL="$(cd ../SPIRV-Cross && pwd)"
GIT_CONFIG_COUNT=2 \
GIT_CONFIG_KEY_0="url.${SC_LOCAL}.insteadof" \
GIT_CONFIG_VALUE_0="https://github.com/distal-eng/SPIRV-Cross.git" \
GIT_CONFIG_KEY_1="url.${SC_LOCAL}.insteadof" \
GIT_CONFIG_VALUE_1="https://github.com/distal-eng/SPIRV-Cross" \
./fetchDependencies --macos
```

## 3. Build Universal `libMoltenVK.dylib`

### Option A — Xcode Build (`make macos`, Recommended)

```sh
make macos
```

This compiles both `arm64` and `x86_64` slices targeting `MACOSX_DEPLOYMENT_TARGET = 27.0` with
Release optimization, ThinLTO (with `vulkan.mm` built `-fno-lto` to preserve exported Vulkan alias
symbols), and `MVK_ENABLE_TEST_KNOBS=0`. The universal output is written to:

- `Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib`
- `Package/Latest/MoltenVK/dylib/macOS/MoltenVK_icd.json`

> [!NOTE]
> `make macos` does **not** automatically rebuild `External/SPIRV-Cross` after local edits inside
> `External/`. If you modify `SPIRV-Cross` locally, rebuild the `ExternalDependencies-macOS` Xcode
> scheme first (or re-run `./fetchDependencies --macos`), then run `make macos`.

### Option B — CMake + Ninja Universal Release Build

```sh
cmake -S . -B build-macos -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_OSX_ARCHITECTURES="arm64;x86_64" \
  -DMVK_ENABLE_TEST_KNOBS=OFF
cmake --build build-macos --target MoltenVK
```

The built universal library is emitted at `build-macos/MoltenVK/libMoltenVK.dylib`. When deploying
Option B output with `Docs/tools/deploy_yamvk_to_crossover.sh`, pass
`--src ../YamVK/build-macos/MoltenVK/libMoltenVK.dylib` explicitly (auto-discovery checks
`Package/Latest` and `Package/Release`).

## 4. Verify Universal Slices and Code Signature

Before deploying to CrossOver, confirm the dylib contains both `arm64` and `x86_64` architectures
and passes `codesign --verify`:

```sh
DYLIB="Package/Latest/MoltenVK/dylib/macOS/libMoltenVK.dylib"
lipo -archs "$DYLIB"
# Expected: x86_64 arm64  (or: arm64 x86_64)

codesign --verify --verbose=2 "$DYLIB"
```

If you re-sign locally for ad-hoc execution, always keep the bundle identifier generic and use
ad-hoc signing (`-`):

```sh
codesign --force --sign - --identifier libMoltenVK "$DYLIB"
```

## 5. Optional — Build the Independent `dlss/` Dual-API NGX Provider

Titles that use Vulkan Streamline / DLSS (such as *DOOM: The Dark Ages*) can bridge DLSS Super
Resolution and DLAA onto Apple `MetalFX` via `YamVK/dlss/`:

```sh
sh dlss/build.sh
```

This produces `dlss/build/_nvngx.dll` and `dlss/build/nvngx.dll` (`x86_64` PE32+, 81 exports) and
verifies export parity against `dlss/nvngx_mvk.def`. Official prebuilt archives are also available
under [`distal-eng/YamVK` GitHub Releases](https://github.com/distal-eng/YamVK/releases).

## Next Steps

Proceed to [`DEPLOY_TO_CROSSOVER.md`](DEPLOY_TO_CROSSOVER.md) to install `libMoltenVK.dylib` into
CrossOver's `lib/aarch64` and `lib/x86_64` directories safely.
