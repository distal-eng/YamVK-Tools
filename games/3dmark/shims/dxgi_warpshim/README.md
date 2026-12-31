# `dxgi_warpshim`

Independent (`Apache-2.0`) app-local `dxgi.dll` proxy for CrossOver D3DMetal bottles, enabling
**3DMark Solar Bay Extreme** and **3DMark Steel Nomad (DX12)** to start cleanly on both `x64` and
native `arm64` CrossOver bottles.

## Why It Is Needed

The 3DMark DirectX 12 workloads call `IDXGIFactory4::EnumWarpAdapter(IID_IDXGIAdapter3)` at startup
without checking the returned `HRESULT`, and then invoke `GetDesc1` on the returned adapter pointer.
CrossOver's GPTK DXGI returns `DXGI_ERROR_UNSUPPORTED` (`0x887a0004`) with a `NULL` adapter, causing
the workload to dereference `NULL` during initialization.

## How It Works

`dxgi_warpshim` forwards all seven GPTK `dxgi.dll` exports (declared in `dxgi.def`) to the builtin
`C:\windows\system32\dxgi.dll`. After each factory is created, it patches `IDXGIFactory4` vtable
slot 27 (`EnumWarpAdapter`) in place:

1. Invoke the runtime's original `EnumWarpAdapter` first.
2. If that call fails or returns `NULL`, return hardware adapter `0` via `EnumAdapters1(0)` plus
   `QueryInterface(riid)`.

All factory and adapter objects remain D3DMetal's own runtime objects, and all rendering proceeds
normally on the GPU. The C source is freestanding Win32-only: the `arm64` `/nodefaultlib` build
imports only `kernel32.dll` (zero CRT/libgcc), while the `x64` MinGW-w64 build links standard UCRT
DLL startup. On native ARM64, D3DMetal's `DXGIFactory_DirectVTable` resides in host Mach-O `__DATA`
(outside Wine's `VirtualProtect` map), so `ERROR_INVALID_PARAMETER` (`87`) falls back to writing
slot 27 directly on ARM64 only. Each invocation appends diagnostics to `dxgi_warpshim.log` next to
the DLL.

## Building From Source (or Downloading Prebuilt Releases)

This repository is source-only. Official prebuilt `x64/dxgi.dll` and `arm64/dxgi.dll` binaries are
published in `YamVK-Tools-1.0-dxgi-warpshim.zip` alongside `YamVK-Tools-1.0-SHA256SUMS.txt` on
[`distal-eng/YamVK` GitHub Releases](https://github.com/distal-eng/YamVK/releases).

### Toolchain Prerequisites

- **For `x64` (`dxgi.dll`):** Homebrew `mingw-w64` (`x86_64-w64-mingw32-gcc`).
- **For `arm64` (`dxgi.dll`):** Homebrew `llvm` (`clang` + `llvm-dlltool`), plus `lld-link`
  (Homebrew `lld`/`llvm`) or `rust-lld` (via `rustup`), and `mingw-w64` headers.

To compile locally (producing deterministic PE32+ binaries with `TimeDateStamp == 0` and `-g0`):

```sh
./build.sh [outdir]                 # mingw-w64 x86_64 -> outdir/dxgi.dll
./build.sh --arch arm64 [outdir]    # clang aarch64-w64-mingw32 + lld /nodefaultlib -> outdir/dxgi.dll
./build.sh --arch all [outdir]      # x64 in outdir/dxgi.dll, arm64 in outdir/arm64/dxgi.dll
```

## Installation & Removal

Copy the matching-architecture `dxgi.dll` next to the 3DMark workload executable (Wine loads an
application-directory DLL ahead of builtins by default, so no `WINEDLLOVERRIDES` entry is needed):

- **x64 Solar Bay Extreme:** `steamapps/common/3DMark/dlc/solar-bay-extreme-test/windows/bin/x64/dxgi.dll`
- **arm64 Solar Bay Extreme:** `steamapps/common/3DMark/dlc/solar-bay-extreme-test/windows/bin/arm64/dxgi.dll`
- **x64 Steel Nomad:** `steamapps/common/3DMark/dlc/steel-nomad-test/windows/bin/x64/dxgi.dll`
- **arm64 Steel Nomad:** `steamapps/common/3DMark/dlc/steel-nomad-test/windows/bin/arm64/dxgi.dll`

To uninstall, delete `dxgi.dll` and `dxgi_warpshim.log` from those directories.

## Interoperability Notice (`17 U.S.C. § 1201(f)`)

`dxgi_warpshim` is independently authored from publicly documented Microsoft DirectX DXGI and Win32
interfaces strictly to achieve software interoperability under **17 U.S.C. § 1201(f)**. It is not
affiliated with or endorsed by UL Solutions, CodeWeavers Inc., Microsoft Corporation, or Apple Inc.
