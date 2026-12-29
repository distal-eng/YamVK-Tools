/* Copyright (c) 2026 distal-eng (AI-generated; see NOTICE) */
/* SPDX-License-Identifier: Apache-2.0 */
/*
 * dxgi_warpshim — app-local dxgi.dll proxy for CrossOver/D3DMetal bottles.
 *
 * Problem: 3DMark Solar Bay Extreme / Steel Nomad DX12 unconditionally call
 * IDXGIFactory4::EnumWarpAdapter (vtable slot 27), ignore the HRESULT, and call GetDesc1 on
 * the result. Windows always has a WARP adapter; CrossOver's GPTK DXGI returns none, so the
 * workload dereferences NULL at startup.
 *
 * Fix: forward every dxgi.dll export to the real (builtin) C:\windows\system32\dxgi.dll. After each factory is
 * created, patch the factory's IDXGIFactory4 vtable slot 27 in place: call the real EnumWarpAdapter first; if it
 * fails or returns NULL, answer with hardware adapter 0 (EnumAdapters1(0) + QueryInterface(riid)). The factory and
 * adapter objects stay the runtime's own objects, so D3DMetal's internal casts are untouched.
 *
 * Source is freestanding Win32-only: the ARM64 clang+lld /nodefaultlib build imports only kernel32.dll (zero CRT or
 * libcalls), while the x64 mingw-w64 build links default UCRT DLL startup. Exports are driven by dxgi.def. On native
 * ARM64, D3DMetal's DXGIFactory_DirectVTable lives in host Mach-O __DATA (currently RW, outside Wine's VirtualProtect
 * map), so ERROR_INVALID_PARAMETER (87) falls back to writing slot 27 directly on ARM64 only.
 * Log: dxgi_warpshim.log next to the DLL.
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dxgi1_4.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

typedef HRESULT(WINAPI *PFN_CreateFactory)(REFIID, void **);
typedef HRESULT(WINAPI *PFN_CreateFactory2)(UINT, REFIID, void **);
typedef HRESULT(WINAPI *PFN_GetDebugInterface1)(UINT, REFIID, void **);
typedef HRESULT(WINAPI *PFN_DeclareRemoval)(void);
typedef HRESULT(WINAPI *PFN_Generic7)(ULONG_PTR, ULONG_PTR, ULONG_PTR, ULONG_PTR, ULONG_PTR, ULONG_PTR, ULONG_PTR);
typedef HRESULT(STDMETHODCALLTYPE *PFN_EnumWarpAdapter)(IDXGIFactory4 *, REFIID, void **);

#define WARP_SLOT 27 /* IUnknown 0-2, IDXGIObject 3-6, IDXGIFactory 7-11, 1: 12-13, 2: 14-24, 3: 25, 4: 26-27 */

static const GUID kIID_IDXGIFactory4 = {
    0x1bc6ea02, 0xef36, 0x464f, { 0xbf, 0x0c, 0x21, 0xca, 0x39, 0xe5, 0x16, 0x8a }
};

#define MAX_PATCHED_VTBLS 8

typedef struct {
    void **vtbl;
    PFN_EnumWarpAdapter orig;
} vtbl_entry_t;

static HMODULE g_real;
static HMODULE g_self;
static CRITICAL_SECTION g_lock;
static vtbl_entry_t g_vtbls[MAX_PATCHED_VTBLS];
static unsigned g_vtblCount;

static void shim_copy_bytes(void *dst, const void *src, size_t n)
{
    volatile unsigned char *d = (volatile unsigned char *)dst;
    const volatile unsigned char *s = (const volatile unsigned char *)src;
    for (size_t i = 0; i < n; ++i) d[i] = s[i];
}

#ifdef DXGI_WARPSHIM_NOSTDLIB
void *memcpy(void *dst, const void *src, size_t n)
{
    shim_copy_bytes(dst, src, n);
    return dst;
}

void *memset(void *dst, int c, size_t n)
{
    volatile unsigned char *d = (volatile unsigned char *)dst;
    unsigned char v = (unsigned char)c;
    for (size_t i = 0; i < n; ++i) d[i] = v;
    return dst;
}
#endif

typedef struct {
    char *data;
    size_t cap;
    size_t len;
} shim_buf_t;

static void shim_append_char(shim_buf_t *b, char ch)
{
    if (b->len + 1 < b->cap) b->data[b->len++] = ch;
}

static void shim_append_str(shim_buf_t *b, const char *s)
{
    if (!s) s = "(null)";
    while (*s && b->len + 1 < b->cap) b->data[b->len++] = *s++;
}

static void shim_append_uint(shim_buf_t *b, unsigned long long val, unsigned base, int width, int zero_pad)
{
    static const char digits[] = "0123456789abcdef";
    char tmp[32];
    int n = 0;
    if (val == 0) {
        tmp[n++] = '0';
    } else {
        while (val != 0 && n < (int)sizeof(tmp)) {
            tmp[n++] = digits[val % base];
            val /= base;
        }
    }
    char pad = zero_pad ? '0' : ' ';
    while (n < width) {
        shim_append_char(b, pad);
        --width;
    }
    while (n > 0) shim_append_char(b, tmp[--n]);
}

static void shim_vformat(shim_buf_t *b, const char *fmt, va_list ap)
{
    while (*fmt && b->len + 1 < b->cap) {
        if (*fmt != '%') {
            shim_append_char(b, *fmt++);
            continue;
        }
        ++fmt;
        if (*fmt == '%') {
            shim_append_char(b, '%');
            ++fmt;
            continue;
        }
        int zero_pad = 0;
        if (*fmt == '0') {
            zero_pad = 1;
            ++fmt;
        }
        int width = 0;
        while (*fmt >= '0' && *fmt <= '9') {
            width = width * 10 + (*fmt - '0');
            ++fmt;
        }
        int is_long = 0;
        if (*fmt == 'l') {
            is_long = 1;
            ++fmt;
        }
        char spec = *fmt ? *fmt++ : '\0';
        switch (spec) {
        case 's':
            shim_append_str(b, va_arg(ap, const char *));
            break;
        case 'p': {
            uintptr_t pv = (uintptr_t)va_arg(ap, void *);
            shim_append_str(b, "0x");
            shim_append_uint(b, (unsigned long long)pv, 16, (int)(sizeof(void *) * 2), 1);
            break;
        }
        case 'u': {
            unsigned long long uv = is_long ? (unsigned long long)va_arg(ap, unsigned long)
                                            : (unsigned long long)va_arg(ap, unsigned int);
            shim_append_uint(b, uv, 10, width, zero_pad);
            break;
        }
        case 'x': {
            unsigned long long xv = is_long ? (unsigned long long)va_arg(ap, unsigned long)
                                            : (unsigned long long)va_arg(ap, unsigned int);
            shim_append_uint(b, xv, 16, width, zero_pad);
            break;
        }
        default:
            shim_append_char(b, '%');
            if (spec) shim_append_char(b, spec);
            break;
        }
    }
    if (b->cap > 0) b->data[b->len] = '\0';
}

static void shim_format(shim_buf_t *b, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    shim_vformat(b, fmt, ap);
    va_end(ap);
}

static void shim_log(const char *fmt, ...)
{
    static const char log_name[] = "dxgi_warpshim.log";
    char path[MAX_PATH];
    DWORD n = GetModuleFileNameA(g_self, path, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return;
    DWORD slash = n;
    for (DWORD i = 0; i < n; ++i) {
        if (path[i] == '\\') slash = i;
    }
    if (slash >= n) return;
    size_t name_len = sizeof(log_name); /* includes NUL */
    if ((size_t)slash + 1 + name_len > MAX_PATH) return;
    shim_copy_bytes(path + slash + 1, log_name, name_len);

    HANDLE h = CreateFileA(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                           OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return;

    SYSTEMTIME st;
    GetLocalTime(&st);
    char line[1024];
    shim_buf_t b;
    b.data = line;
    b.cap = sizeof(line) - 1; /* reserve 1 byte so trailing '\n' is never truncated */
    b.len = 0;
    shim_format(&b, "%02u:%02u:%02u.%03u pid=%lu ", (unsigned)st.wHour, (unsigned)st.wMinute, (unsigned)st.wSecond,
                (unsigned)st.wMilliseconds, (unsigned long)GetCurrentProcessId());

    va_list ap;
    va_start(ap, fmt);
    shim_vformat(&b, fmt, ap);
    va_end(ap);

    b.data[b.len++] = '\n';
    DWORD written = 0;
    WriteFile(h, b.data, (DWORD)b.len, &written, NULL);
    CloseHandle(h);
}

static void *real_proc(const char *name)
{
    EnterCriticalSection(&g_lock);
    if (!g_real) {
        WCHAR sys[MAX_PATH];
        UINT n = GetSystemDirectoryW(sys, MAX_PATH);
        HMODULE mod = NULL;
        if (n > 0 && n < MAX_PATH - 12) {
            lstrcatW(sys, L"\\dxgi.dll");
            mod = LoadLibraryW(sys);
        }
        shim_log("load real dxgi: %p (self %p)%s", (void *)mod, (void *)g_self,
                 mod == g_self ? " ERROR: resolved to the shim itself" : "");
        if (mod && mod != g_self) g_real = mod;
    }
    HMODULE real = g_real;
    LeaveCriticalSection(&g_lock);
    FARPROC fp = real ? GetProcAddress(real, name) : NULL;
    if (!fp) shim_log("missing real export %s", name);
    void *p;
    shim_copy_bytes(&p, &fp, sizeof(p)); /* function pointer -> void* without -Wcast-function-type */
    return p;
}

static HRESULT STDMETHODCALLTYPE hook_EnumWarpAdapter(IDXGIFactory4 *self, REFIID riid, void **ppv)
{
    HRESULT hr = E_NOTIMPL;
    PFN_EnumWarpAdapter orig = NULL;
    void **self_vtbl = self ? *(void ***)self : NULL;
    unsigned cnt = __atomic_load_n(&g_vtblCount, __ATOMIC_ACQUIRE);
    if (cnt > MAX_PATCHED_VTBLS) cnt = MAX_PATCHED_VTBLS;
    for (unsigned i = 0; i < cnt; ++i) {
        if (g_vtbls[i].vtbl == self_vtbl) {
            orig = __atomic_load_n(&g_vtbls[i].orig, __ATOMIC_ACQUIRE);
            break;
        }
    }
    if (ppv) *ppv = NULL;
    if (orig) hr = orig(self, riid, ppv);
    if (SUCCEEDED(hr) && ppv && *ppv) {
        shim_log("EnumWarpAdapter: runtime returned a WARP adapter (hr=0x%08lx); passing through", (unsigned long)hr);
        return hr;
    }
    if (!ppv) return E_INVALIDARG;
    IDXGIAdapter1 *a = NULL;
    HRESULT hr2 = IDXGIFactory4_EnumAdapters1(self, 0, &a);
    if (FAILED(hr2) || !a) {
        shim_log("EnumWarpAdapter: runtime hr=0x%08lx; EnumAdapters1(0) failed hr=0x%08lx", (unsigned long)hr,
                 (unsigned long)hr2);
        return FAILED(hr) ? hr : DXGI_ERROR_NOT_FOUND;
    }
    hr2 = IDXGIAdapter1_QueryInterface(a, riid, ppv);
    DXGI_ADAPTER_DESC1 d;
    char name[384];
    name[0] = '?';
    name[1] = '\0';
    if (SUCCEEDED(IDXGIAdapter1_GetDesc1(a, &d))) {
        d.Description[127] = 0;
        if (WideCharToMultiByte(CP_UTF8, 0, d.Description, -1, name, (int)sizeof(name), NULL, NULL) <= 0) {
            name[0] = '?';
            name[1] = '\0';
        }
        name[sizeof(name) - 1] = '\0';
    }
    IDXGIAdapter1_Release(a);
    shim_log("EnumWarpAdapter: runtime hr=0x%08lx -> substituted hardware adapter 0 '%s' (QI hr=0x%08lx)",
             (unsigned long)hr, name, (unsigned long)hr2);
    return hr2;
}

static void record_vtbl_entry_locked(unsigned slot, void **vtbl, PFN_EnumWarpAdapter orig, unsigned new_count)
{
    g_vtbls[slot].vtbl = vtbl;
    __atomic_store_n(&g_vtbls[slot].orig, orig, __ATOMIC_RELEASE);
    __atomic_store_n(&g_vtblCount, new_count, __ATOMIC_RELEASE);
}

static void patch_factory(void *obj)
{
    if (!obj) return;
    IUnknown *unk = (IUnknown *)obj;
    IDXGIFactory4 *f4 = NULL;
    if (FAILED(IUnknown_QueryInterface(unk, &kIID_IDXGIFactory4, (void **)&f4)) || !f4) {
        shim_log("factory %p: no IDXGIFactory4, not patched", obj);
        return;
    }
    void **vtbl = *(void ***)f4;
    if (!vtbl) {
        IDXGIFactory4_Release(f4);
        return;
    }
    EnterCriticalSection(&g_lock);
    if (__atomic_load_n(&vtbl[WARP_SLOT], __ATOMIC_ACQUIRE) != (void *)hook_EnumWarpAdapter) {
        unsigned slot = g_vtblCount;
        for (unsigned i = 0; i < g_vtblCount && i < MAX_PATCHED_VTBLS; ++i) {
            if (g_vtbls[i].vtbl == vtbl) {
                slot = i;
                break;
            }
        }
        if (slot >= MAX_PATCHED_VTBLS) {
            shim_log("WARNING: patched vtable table full (%u); refusing to patch vtbl %p", (unsigned)MAX_PATCHED_VTBLS,
                     (void *)vtbl);
        } else {
            unsigned new_count = (slot == g_vtblCount) ? (g_vtblCount + 1) : g_vtblCount;
            PFN_EnumWarpAdapter orig = (PFN_EnumWarpAdapter)vtbl[WARP_SLOT];
            DWORD old;
            if (VirtualProtect(&vtbl[WARP_SLOT], sizeof(void *), PAGE_READWRITE, &old)) {
                record_vtbl_entry_locked(slot, vtbl, orig, new_count);
                __atomic_store_n(&vtbl[WARP_SLOT], (void *)hook_EnumWarpAdapter, __ATOMIC_RELEASE);
                VirtualProtect(&vtbl[WARP_SLOT], sizeof(void *), old, &old);
                FlushInstructionCache(GetCurrentProcess(), &vtbl[WARP_SLOT], sizeof(void *));
                shim_log("factory %p: patched EnumWarpAdapter (slot %u, vtbl %p, orig %p)", obj, slot, (void *)vtbl,
                         (void *)orig);
            } else {
                DWORD err = GetLastError();
#if defined(__aarch64__) || defined(_M_ARM64)
                if (err == ERROR_INVALID_PARAMETER) {
                    shim_log(
                        "factory %p: VirtualProtect returned 87 on vtbl %p (host Mach-O __DATA); patching directly",
                        obj, (void *)vtbl);
                    record_vtbl_entry_locked(slot, vtbl, orig, new_count);
                    __atomic_store_n(&vtbl[WARP_SLOT], (void *)hook_EnumWarpAdapter, __ATOMIC_RELEASE);
                    FlushInstructionCache(GetCurrentProcess(), &vtbl[WARP_SLOT], sizeof(void *));
                    shim_log("factory %p: patched EnumWarpAdapter directly (slot %u, vtbl %p, orig %p)", obj, slot,
                             (void *)vtbl, (void *)orig);
                } else {
                    shim_log("factory %p: VirtualProtect failed (%lu) on vtbl %p", obj, (unsigned long)err,
                             (void *)vtbl);
                }
#else
                shim_log("factory %p: VirtualProtect failed (%lu) on vtbl %p", obj, (unsigned long)err, (void *)vtbl);
#endif
            }
        }
    }
    LeaveCriticalSection(&g_lock);
    IDXGIFactory4_Release(f4);
}

HRESULT WINAPI CreateDXGIFactory(REFIID riid, void **ppv)
{
    PFN_CreateFactory p = (PFN_CreateFactory)real_proc("CreateDXGIFactory");
    if (!p) return E_FAIL;
    HRESULT hr = p(riid, ppv);
    if (SUCCEEDED(hr) && ppv) patch_factory(*ppv);
    return hr;
}

HRESULT WINAPI CreateDXGIFactory1(REFIID riid, void **ppv)
{
    PFN_CreateFactory p = (PFN_CreateFactory)real_proc("CreateDXGIFactory1");
    if (!p) return E_FAIL;
    HRESULT hr = p(riid, ppv);
    if (SUCCEEDED(hr) && ppv) patch_factory(*ppv);
    return hr;
}

HRESULT WINAPI CreateDXGIFactory2(UINT flags, REFIID riid, void **ppv)
{
    PFN_CreateFactory2 p = (PFN_CreateFactory2)real_proc("CreateDXGIFactory2");
    if (!p) return E_FAIL;
    HRESULT hr = p(flags, riid, ppv);
    if (SUCCEEDED(hr) && ppv) patch_factory(*ppv);
    return hr;
}

HRESULT WINAPI DXGIGetDebugInterface1(UINT flags, REFIID riid, void **ppv)
{
    PFN_GetDebugInterface1 p = (PFN_GetDebugInterface1)real_proc("DXGIGetDebugInterface1");
    return p ? p(flags, riid, ppv) : E_NOINTERFACE;
}

HRESULT WINAPI DXGIDeclareAdapterRemovalSupport(void)
{
    PFN_DeclareRemoval p = (PFN_DeclareRemoval)real_proc("DXGIDeclareAdapterRemovalSupport");
    return p ? p() : S_OK;
}

/* Integer/pointer-only signatures (Wine: HMODULE, IDXGIFactory*, IDXGIAdapter*, UINT, const D3D_FEATURE_LEVEL*, UINT,
 * void** and const layer*, UINT): forwarding seven pointer-width args is ABI-exact on x64 and arm64. */
HRESULT WINAPI DXGID3D10CreateDevice(ULONG_PTR a, ULONG_PTR b, ULONG_PTR c, ULONG_PTR d,
                                     ULONG_PTR e, ULONG_PTR f, ULONG_PTR g)
{
    PFN_Generic7 p = (PFN_Generic7)real_proc("DXGID3D10CreateDevice");
    return p ? p(a, b, c, d, e, f, g) : E_FAIL;
}

HRESULT WINAPI DXGID3D10RegisterLayers(ULONG_PTR a, ULONG_PTR b)
{
    PFN_Generic7 p = (PFN_Generic7)real_proc("DXGID3D10RegisterLayers");
    return p ? p(a, b, 0, 0, 0, 0, 0) : E_FAIL;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        g_self = inst;
        InitializeCriticalSection(&g_lock);
        DisableThreadLibraryCalls(inst);
        char exe[MAX_PATH];
        exe[0] = '?';
        exe[1] = '\0';
        GetModuleFileNameA(NULL, exe, MAX_PATH);
        exe[MAX_PATH - 1] = '\0';
        shim_log("attach: %s", exe);
    }
    return TRUE;
}
