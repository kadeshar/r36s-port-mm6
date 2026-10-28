# Optional immediate FPS renderer

This **opt-in** Win32 `ddraw.dll` is built from FunkyFr3sh/cnc-ddraw **v7.1.0.0**, with the MIT-licensed renderer-only HUD patch. It does not replace the normal `compat/ddraw.dll`. The MM6 launcher selects it only for the legacy level-1 fallback and stages it in volatile work.

When selected, every rendered game frame includes `FPS: --` at the top left until the first valid sampling window (at least 0.5 seconds after the first completed presentation). It then shows rounded **completed renderer presentations / elapsed wall-clock time**, measured with QueryPerformanceCounter. This is renderer FPS, not simulation ticks, requested cap, monitor refresh, or a guessed value. Identical frames presented again count as presentations. Sampling resets on renderer restart, window/primary/mode changes or output resize. No hotkey, text entry, chat, helper process, new input hook, game-data inspection, ReadProcessMemory, or HUD log output is involved. Existing upstream compatibility hooks remain unchanged.

## Implementation

A shared 3x5 bitmap font (2x scale) draws a small black-backed HUD onto a **renderer-private snapshot**, used as input to GDI blitting, OpenGL texture upload, and D3D9 texture upload. It never changes the game surface's pixel storage or pointer, and never changes a palette. This avoids the concurrent-game-blit corruption that save/restore directly on a game's primary surface could cause. Upstream global/surface locking is retained unchanged. Games that ignore surface locks can still tear during the snapshot, as with upstream rendering, but HUD processing cannot overwrite their writes.

8-bit output uses the actual palette's darkest/lightest existing entries; 16-bit RGB555/RGB565 and 32-bit output use black/white pixels. A degenerate all-one-color palette necessarily cannot display contrasting text. Normal game palettes are supported. The small fixed HUD is clipped safely to small surfaces. Existing upstream crop/upscale behavior applies to the source image and may crop the HUD in special nonstandard modes.

One reusable allocation and one surface copy per rendered frame are added (approximately 300 KiB for 640x480x8). The HUD changes independently of game damage, so GPU uploads are requested on every rendered frame. No per-frame allocation, GDI font/DC creation, file I/O, or logging. Allocation failure safely falls back to the untouched upstream pixels without a HUD. Buffer capacity is reset/reclaimed on renderer/mode changes; at most one snapshot is retained per initialized backend until process exit/restart.

## Build and tests

The migrated tree carries the prebuilt artifact, upstream provenance, patch, and license. The original Windows builder and native test sources are not part of this release tree; any rebuild must use a disposable `.temp/fps-renderer` workspace and refresh the artifact hash in `runtime-manifest.json`. Static repository tests validate the shipped file and staging rules. No game, Wine, Box86, or physical R36S test is claimed.

`manifest.json` records artifact size/SHA256, upstream archive provenance, and historical build metadata. `source.patch` contains the minimal upstream renderer diff and `LICENSE.txt` retains upstream notices.

## Verification limits

Native Windows tests do **not** establish physical R36S/Wine/Box86 behavior, visual legibility in every game mode, hardware GPU performance, or OpenGL/D3D9 runtime correctness. Physical R36S hardware is unavailable here. GPU paths share the tested drawing/sampling code and are build-checked; only a successful backend-specific runtime test would establish their runtime behavior. Consult the manifest and build/test report for actual results rather than interpreting test-source presence as a pass.
