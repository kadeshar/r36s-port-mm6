# Independent presentation diagnostics

Optional cnc-ddraw 7.1.0.0 Win32 static-CRT DLL. This is neither the default DLL nor the legacy FPS HUD DLL. `scripts/run-game.sh` selects it for overlay levels 1–4 and copies it into the private volatile `$MM6_WORK/game` tree; it never replaces a file in imported `gamedata`. There is no `present_renderer.py` selector in this MM6 payload.

## Fixed numeric wire format

Windows current directory must be a fresh, session-volatile work directory. The upstream-compatible DLL uses the fixed basename `pd2-present.jsonl`, opens it with `CREATE_NEW`, and refuses existing files/links. No filename option, environment override, network, raw strings, screenshot, framebuffer snapshot or instrumentation pixel modification. Upstream's fallback warning HUD is removed. Ordinary upstream rendering behavior otherwise remains intact.

Every line contains exactly these integer-valued fields:

- `event`: 1 = `render_sample`; 2 = backend-entry `render_status`; 3 = first-success `render_status`.
- `backend`: 1 = GDI; 2 = OpenGL. There is no Direct3D instrumentation.
- `frames`: successful presentation API calls in this interval. GDI requires nonzero/non-GDI_ERROR return from StretchDIBits/SetDIBitsToDevice, or a successful Battle.net FillRect. OpenGL requires successful SwapBuffers. Repeated or unchanged frames still count; this is **not game simulation FPS**.
- `duration_ms`: monotonic QPC elapsed interval, at least 1000 for samples; no catch-up bursts.
- `width`, `height`: render-target dimensions, integers 1..65535.

Status event 2 has `frames=0,duration_ms=0`, occurs at backend entry only after `IsWindow(g_ddraw.hwnd)`, and proves **a valid window handle/backend entry**, not a successful presentation or physical display. OpenGL context setup may subsequently fall back to GDI; each backend gets its own entry record. Samples identify the actual presentation path.

Event 3 has `frames=1,duration_ms=0` and is emitted immediately on the first successful presentation API call, **once per backend per process** (not reset on backend restarts). It confirms API success even if the game then idles before a one-second sample. The parent maps it to `render_status` with `status=first_present`. It does not force extra rendering, prove changed pixels, or confirm a physical display. That presentation remains counted normally in the next interval sample; event 3 is not an extra frame.

Sampling is render-loop driven; a completely blocked or stopped loop emits no further samples. A running loop with failed calls can emit zero-frame samples. There is no background timer or GUI requirement for tests. Backend restarts reset their sample interval but **never reset the process-wide byte budget**. Logging stops permanently on any write failure or before the next line would exceed **262144 bytes**; no rotation, truncation, retries or unbounded append. A single shared nonblocking gate serializes both backends. The output handle permits readers but denies other Windows writers/deleters while open. File boundedness assumes the caller's private session directory.

The renderer writes only bounded numeric telemetry. The MM6 overlay reads the file from the private session work tree; no network, screenshot, or game-data inspection is involved.

## Build and test (no GUI)

From the project root:

```text
# The prebuilt artifact is validated by runtime-manifest.json.
python -m unittest discover -s tests -p test_layout.py -v
```

A rebuild requires the pinned cnc-ddraw source, a Win32 MSVC toolchain, and a separate disposable `.temp/` build directory. This repository does not claim a local renderer rebuild or a physical R36S test. Static tests validate artifact pins and launcher staging only.

`source.patch` includes instrumentation header and build project changes; `LICENSE.txt` retains upstream MIT, Detours and LodePNG notices. `manifest.json` pins archive, DLL, build inputs and patch. Rebuilds must match the renderer artifact pin before deployment; the MM6 launcher verifies the shipped runtime manifest before starting.
