# Might and Magic VI — R36S PortMaster Port

Might and Magic VI: The Mandate of Heaven port for the R36S handheld. Runtime stack: GDI cnc-ddraw, Wine 8.0 x86, Box86 ARMHF, Xwayland, and Weston DRM/KMS at 640x480.

This repository follows the production layout used by the Project Diablo 2 R36S port. See [`AGENTS.md`](AGENTS.md) for hardware, safety, launcher, logging, and validation rules. Read [`memory.md`](memory.md) before repeating an experiment.

## Repository layout

```text
sdcard/ports/
├── Might and Magic VI.sh
└── mm6/
    ├── compat/
    ├── gamedata/
    ├── runtime/
    └── scripts/
```

Copy the contents of `sdcard/ports/` directly into the console's `ports/` directory. Do not build a ZIP or use a generated `dist/` directory. The checked production boundary is recorded in [`docs/PAYLOAD-AUDIT.md`](docs/PAYLOAD-AUDIT.md).

## Game data

The port payload contains the base MM6 executable from the migrated base. Install the remaining legal GOG/retail game files into:

```text
ports/mm6/gamedata/
```

Do not copy saves into the repository. On the console, keep existing game data and saves in place. The launcher stages wrapper DLLs, generated configuration, and the game’s writable `data/new.lod` working file in a private volatile directory; imported game data is mounted read-only, with an existing `Saves`/`saves` directory exposed only for user gameplay saves.

## Runtime and startup

- Weston owns DRM card0 and uses GL composition; MM6 itself stays on the GDI renderer.
- Box86 uses `BIGBLOCK=2`, `SAFEFLAGS=1`, `STRONGMEM=0`, and `CALLRET=0`.
- The launcher can reuse an installed compatible Wine/Box86 runtime. If unavailable, it extracts the bundled Wine archive and uses the bundled stock Box86 fallback.
- The startup menu selects audio (`OFF` or `ON`) and performance overlay (`OFF`, Levels 1–4). Choices persist in the user state directory.
- Performance overlay telemetry is read from volatile session work, never from imported game data. Levels 3–4 show FPS, average FPS, 1% low, and 0.1% low; FN+R1 cycles levels and FN+R2 resets statistics.

## Logs

Runtime logs are written inside the payload and are not release files:

- `log.txt` — Wine/Box86/game stdout and stderr;
- `weston-session.log` and `weston.log` — compositor/session diagnostics;
- `logs/launcher.log` — PortMaster/runtime selection and launcher phases;
- `logs/events.log` — bounded MM6 phase markers;
- `freeze-watch.log` and `freeze-dumps/` — watchdog evidence after a detected or manually triggered stall;
- `overlay.log` and `osk.log` — optional overlay/keyboard diagnostics.

Logs must not contain Xauthority cookies, passwords, full environments, or save contents.

## Validation boundary

Agent checks are static/synthetic: shell syntax, Python compilation, metadata parsing, manifest/hash checks, and unit tests. Agents must never launch MM6 locally or on the console. After copying the payload, the user must launch and test the game on the R36S and report audio, controls, saves, overlay, and long-session behavior.

Historical diagnostics and failed experiments live under [`docs/diagnostics/`](docs/diagnostics/). They are evidence only, not proof of current hardware behavior.
