# Third-Party Notices & Interoperability Attributions (`distal-eng/YamVK-Tools`)

All original `distal-eng` files in this repository are licensed under the
**Apache License, Version 2.0 (`Apache-2.0`)** with the scoped `CC0 1.0 Universal`
(`CC0-1.0`) fallback described in [`NOTICE`](NOTICE).

## Interoperability Notice (`17 U.S.C. § 1201(f)`)

Independent interoperability components provided in this repository — specifically the
app-local `dxgi.dll` `EnumWarpAdapter` proxy source under
`games/3dmark/shims/dxgi_warpshim/` — as well as bottle-configuration helpers that
stage the independent Dual-API NGX bridge from [`distal-eng/YamVK`](https://github.com/distal-eng/YamVK)
(`dlss/`), are independently authored from publicly documented interfaces (Microsoft
DirectX DXGI headers, Wine/CrossOver public environment conventions, and public
Vulkan/MetalFX specifications) strictly for software interoperability in accordance
with **17 U.S.C. § 1201(f)**.

No proprietary vendor binaries, shaders, or disassembled code are distributed in this
repository.

## Third-Party Ecosystem References & Trademarks

- **MoltenVK & Khronos Specifications:** `YamVK-Tools` is designed to pair with
  [`distal-eng/YamVK`](https://github.com/distal-eng/YamVK), an unofficial community fork
  of Khronos `MoltenVK` (originally created by The Brenwill Workshop Ltd. under
  `Apache-2.0`) and [`distal-eng/SPIRV-Cross`](https://github.com/distal-eng/SPIRV-Cross)
  (`Apache-2.0`). Neither `YamVK` nor `YamVK-Tools` is affiliated with or endorsed by
  The Khronos Group Inc. or The Brenwill Workshop Ltd.
- **CrossOver & Wine:** Deployment guides and bottle helpers interact with user-installed
  CodeWeavers CrossOver and Wine environments without modifying Wine or CrossOver source
  code. CrossOver is a trademark of CodeWeavers Inc.
- **Apple Platforms:** Build and runtime guides target Apple Silicon (`Apple9` and newer)
  and OS 27+ Metal 4.1 / MetalFX public APIs. Apple, macOS, iOS, iPadOS, visionOS, Xcode,
  Metal, and MetalFX are trademarks of Apple Inc.
- **NVIDIA Interfaces:** GPU identity helpers and Dual-API NGX staging support
  interoperability with games targeting public Vulkan and NVIDIA NGX/Streamline
  interfaces. NVIDIA, GeForce, DLSS, NGX, and Streamline are trademarks of NVIDIA
  Corporation; `distal-eng` is not affiliated with or endorsed by NVIDIA Corporation.
- **Benchmarks & Games:** 3DMark is a trademark of UL Solutions; Steam,
  Half-Life, and Valve Anti-Cheat (VAC) are trademarks of Valve Corporation; DOOM is a
  trademark of id Software LLC. All third-party titles, benchmarks, and DLC remain the
  sole property of their respective owners and must be legally obtained by the user.

See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE) for full license and warranty terms.
