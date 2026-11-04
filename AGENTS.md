# AGENTS.md — Might and Magic VI Port for R36S

This file is the operating contract for work on the Might and Magic VI (MM6) PortMaster port. It is adapted from the Project Diablo 2 R36S port rules, with MM6-specific paths and runtime assumptions replacing Diablo-specific game logic.

## 1. Target hardware and non-negotiable constraints

The target is an R36S handheld using an RK3326 SoC:

| Component | Constraint | Engineering consequence |
|---|---|---|
| CPU | 4x ARM Cortex-A35, about 1.30 GHz | Keep Box86 dynarec conservative and avoid background work. |
| GPU | Mali-G31 MP2, GLES/Vulkan; no desktop GLX in 32-bit userland | Weston owns DRM/KMS; MM6 uses software GDI DirectDraw. |
| RAM | 1 GB shared with the OS and compositor | Avoid swap thrashing, unbounded logs, and duplicate runtimes. |
| Display | 640x480, 4:3 | Keep the game desktop and GDI output at 640x480. |
| Audio | RK817 ALSA, time32 ARMHF compatibility required | Use the bundled legacy ARMHF `libasound.so.2`; do not replace system audio libraries. |
| OS | ArkOS/dArkOS family, aarch64 kernel with ARMHF multilib | Wine and Box86 are x86/ARMHF components; Weston/native providers are aarch64. |
| Input | evdev gamepad and PortMaster GPTOKEYB | Use PortMaster control discovery; do not hard-code a controller device. |

Do not assume a desktop Linux machine, full OpenGL, writable exFAT symlinks, or a second monitor. Hardware behavior is pending user validation on the console.

## 2. Runtime architecture

MM6 is a proprietary 32-bit Windows x86 game. It is not natively compilable for ARM. Production launch path:

```text
MM6.exe / DirectDraw
        |
        v
cnc-ddraw (GDI profile, PE32 x86)
        |
        v
Wine 8.0 x86
        |
        v
Box86 ARMHF JIT dynarec
        |
        +--> X11/Xwayland --> Weston DRM/KMS + Mali composition --> 640x480 LCD
        |
        +--> DSOAL/OpenAL WinMM --> Wine audio --> time32 ARMHF ALSA --> RK817
```

The game renderer is GDI. Weston may use the Mali GPU for composition and scaling; that does not make MM6 an accelerated OpenGL game.

## 3. Production graphics and audio rules

- Weston must use DRM card0 and the GL compositor (`-B drm --drm-device card0 --renderer=gl`). Do not replace production mode with headless Weston, `--renderer=noop`, or a fake framebuffer scaler.
- `ddraw.ini` stays fixed at 640x480, GDI, borderless/nonexclusive settings, and 30 FPS unless a documented user request changes the profile.
- Preserve Box86 production settings:

  ```bash
  export BOX86_DYNAREC=1
  export BOX86_DYNAREC_BIGBLOCK=2
  export BOX86_DYNAREC_SAFEFLAGS=1
  export BOX86_DYNAREC_STRONGMEM=0
  export BOX86_DYNAREC_CALLRET=0
  ```

  Never set `SAFEFLAGS=0` or `CALLRET=1` for production.
- The bundled `compat/alsa-legacy-armhf/libasound.so.2` exists for the ARMHF time32 ABI. Do not install or overwrite system libraries.
- Keep `SDL_AUDIODRIVER=dummy` and `ALSOFT_DRIVERS=winmm` in the Wine/Box86 environment. Audio profiles may be selected by the startup menu, but any change must remain session-local and be logged.
- Do not add a global process kill, system-wide daemon restart, system mixer reset, or permanent `/etc`/`/usr` modification to the launcher. The existing audio menu may apply a temporary `amixer Playback` level only when it records and restores the prior level on session exit.

## 4. Data protection contract

- Never modify `C:\Games\Might and Magic 6`. Treat it as read-only source material. Do not use it as a build output or temporary directory.
- Never use SSH or deployment steps to alter console `gamedata`, `Saves`/`saves`, or user saves. Console game testing belongs exclusively to the user.
- Imported game data under `sdcard/ports/mm6/gamedata/` is treated as read-only by the production namespace. `weston-session.sh` bind-mounts it read-only; `run-game.sh` stages wrapper DLLs, generated configuration, and a writable volatile copy of `data/new.lod` in `$MM6_WORK/game`.
- Existing `gamedata/Saves` or `gamedata/saves` may be exposed read-write to the game so user gameplay can save. If neither exists, the launcher uses `$MM6_STATE/saves`; it must not create a save directory in imported game data.
- Do not ship user saves, Wine prefixes, session locks, logs, cache, or generated telemetry in a release payload.
- Do not import arbitrary files from the protected original-game directory. Users supply missing legal game assets to `gamedata` themselves.

## 5. Repository layout and release boundary

```text
.
├── AGENTS.md
├── README.md
├── memory.md
├── release-files.json          # explicit production allowlist
├── docs/                       # permanent documentation and historical diagnostics
├── tools/                      # offline/static builders and validators
├── tests/                      # synthetic/static tests; never launches MM6
├── .temp/                      # disposable source/build/experiment material
└── sdcard/ports/
    ├── Might and Magic VI.sh  # sole production launcher
    └── mm6/                   # PortMaster payload
        ├── port.json
        ├── gameinfo.xml
        ├── scripts/
        ├── compat/
        ├── runtime/
        └── gamedata/
```

- `sdcard/ports/` is the direct deployment source. Do not create `dist/` packages or ZIP archives after work is complete.
- Keep permanent documentation in root or `docs/`; do not add loose project `.md` files to the SD payload. Third-party license/source files may remain only when required for redistribution.
- Put source snapshots, generated build trees, old binaries, scratch output, and experiments under `.temp/`. Keep `.temp/` out of release manifests.
- Keep one root launcher and one MM6 payload. Do not add alternate launchers or silently retire a working path.
- Runtime binaries and compatibility DLLs need pinned SHA-256/size records. Do not download or install system packages from a launcher.
- Bulky writable runtime state lives in MM6's own `mm6/storage/state.ext4` (1536 MiB) on the ROM card, using the same ext4-image principle as PD2. The launcher mounts it at `$MM6_RUN/state`; Wine, Box86 and the prefix must never be extracted/created on OS/home. The private namespace remaps these paths under its `/run` alias. `$MM6_STATE` in home holds only small settings/lock and existing fallback saves. Never share another port's image/prefix. Generated images are not release files.

## 6. Launcher and namespace rules

- Follow PortMaster handshake: locate `control.txt`, source optional device/mod files, set `PORT_32BIT=Y`, call `get_controls`, honor `GPTOKEYB`/`ESUDO`, and call `pm_finish` on exit.
- Refuse root Wine/game execution. Use a per-session lock and a private `/tmp/mm6-r36s.*` run directory.
- Keep `/run` and `/tmp` isolation and unmount in dependency order. Track exact child PIDs/process groups; never kill by broad process name.
- Create one private Xauthority cookie, use `DISPLAY=:0`, and fail closed on X11/authentication/setup errors.
- Resolve native SDL/EGL/GBM/DRM providers before passing them to Weston/Crusty. Do not feed Crusty proxy libraries back into its native-provider search.
- Stage mutable compatibility files in volatile work. Do not copy renderer/audio DLLs or generated `openal.ini` into imported game data.
- Log phase, selected runtime, renderer/audio profile, file hashes, launch/exit status, and cleanup result without logging cookies, passwords, full environments, or user save content.

## 7. Documentation and memory rules

Read `memory.md` before retrying a failed approach. Add a newest-first entry after each meaningful migration, test, deployment, rollback, or user-reported result. Record:

- request and date;
- files and runtime profile changed;
- static validation performed;
- console access/deployment status;
- user-only test still pending;
- failed approaches and why they are not to be repeated.

Do not record console credentials in documentation. Historical diagnostics may contain device paths or PIDs; keep them under `docs/diagnostics/` and label them historical.

## 8. Validation rules

Agent validation is static or synthetic only:

```text
python -m unittest discover -s tests
python -m unittest discover -s tests -p "test_layout.py"
```

Also run shell syntax checks where Bash is available, Python compilation/import checks, JSON/XML parsing, runtime-manifest verification, and payload allowlist checks. These checks must never launch Wine, Box86, `MM6.exe`, the real game launcher, or a console game.

Only the user launches and tests MM6 on the R36S. After a payload change, give the user the exact SD-card copy path and ask for manual launch/play/exit results. If the user reports a freeze, inspect supplied logs; do not start another game session yourself.

## 9. Git and console operations

Do not run `git commit`, `push`, `pull`, branch changes, resets, or other Git operations unless the user explicitly asks. Do not deploy to or mutate the console during a migration task unless the user explicitly requests deployment or the scoped fresh-install runtime reset below; even then, preserve console gamedata and saves and never launch the game.

### Fresh installation simulation (R36S console)

An explicit user request for a fresh installation reset authorizes only the scoped runtime reset below, not deployment or a game launch. Use `tools/simulate_fresh_install.py`, hardened on 2026-11-03 to implement the safeguards below. Never restore the legacy helper's wrapper deletion from `gamedata`, count-only checks, or ignored errors.

- Refuse if any MM6 game/runtime session is active or its inactivity cannot be established; do not kill processes to proceed.
- Before any change, inventory the exact reset targets and all save directories (including `gamedata/Saves`, `gamedata/saves`, and `$MM6_STATE/saves`, normally `$HOME/.local/share/mm6-r36s/saves`). Back up complete save directories and every reset target to a timestamped location outside the reset scope; verify backups with per-file SHA-256 before removal. Store backups as tar archives so Wine symlinks survive exFAT; never directory-copy Wine onto the ROM partition. Archives must be verified without extraction against source path/type/link/hash inventories.
- Preserve the entire `gamedata` tree and every save directory byte-identical in place, including non-save-extension files. Never delete wrappers/configuration from `gamedata`, even if believed generated.
- Clear only explicitly identified generated logs, Wine prefix, settings, runtime-verification cache, extracted `wine-8.0-x86` / `box86` copies, and stale session state. Preserve the `session.lock` inode while holding its exclusive lock; releasing that lock on exit is sufficient. Exclude saves and unknown paths. MM6's own `storage/state.ext4` / `state.ext4.new` are generated runtime reset targets; refuse reset while either has an attached loop device. Never unmount, detach, or alter another port's state image. No system changes, permission fixes, deployment, or game/runtime launches.
- Fail closed on inspection, backup, hashing, or cleanup errors; never ignore failures or claim success from counts. Compare complete pre/post path inventories and per-file SHA-256 for `gamedata` and all save directories, and verify only approved reset targets changed.
- Once the helper satisfies these requirements, preview first, review its exact scope, then reset (SSH remote execution is the default):

  ```bash
  python tools/simulate_fresh_install.py --dry-run
  python tools/simulate_fresh_install.py
  # Directly on the console instead:
  python3 tools/simulate_fresh_install.py --local --dry-run
  python3 tools/simulate_fresh_install.py --local
  ```

Report backup locations, reset targets, and SHA-256 verification results. Only the user may launch MM6 afterward to test fresh initialization.
