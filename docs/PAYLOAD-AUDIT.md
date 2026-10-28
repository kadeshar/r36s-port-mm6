# MM6 production payload audit

Snapshot after migration: 2026-10-27.

- Source: `sdcard/ports/`.
- Shape: one PortMaster launcher, one `mm6/` payload.
- Files: 60.
- Size: 122,955,312 bytes (117.26 MiB).
- Runtime/compatibility pins: `sdcard/ports/mm6/runtime-manifest.json` and `runtime-lock.json`.
- Allowlist: root `release-files.json`.
- Imported data: base `gamedata/MM6.exe` plus `openal.ini`; users must provide remaining legal game files.
- Excluded: Wine prefix, user saves, `Saves`/`saves`, logs, freeze dumps, bytecode, `.temp` source snapshots, and ZIP/dist output.
- Runtime-generated renderer/audio files are staged in private volatile work and are not written into imported gamedata.
- Non-gamedata payload was deployed after explicit user approval; console gamedata and saves were excluded. The agent did not launch the game; R36S gameplay testing remains user-only.
