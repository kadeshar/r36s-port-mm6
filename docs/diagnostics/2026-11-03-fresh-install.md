# Historical diagnostic: fresh installation reset, 2026-11-03

## Procedure

The PD2 fresh-install procedure in its AGENTS.md is the reference, not its filesystem-specific reset commands. MM6 keeps a home Wine prefix; no PD2 loop-device/state image cleanup applies. Standard instructions now live in the root AGENTS.md. The helper never launches any runtime or game.

Reset scope reviewed by remote dry-run: home `box86`, `menu.conf`, `wine-8.0-x86`, `wineprefix`; port `freeze-dumps`, `freeze-watch.log`, `log.txt`, `log.txt.old`, `logs/events.log`, `logs/launcher.log`, `logs/overlay.log`, `logs/runtime-verify.stamp`, `osk.log`, `weston-session.log`, `weston.log`. The session lock inode stays in place and is held exclusively. All other paths, especially gamedata and save directories, are excluded from reset.

## Failed approach — do not repeat

First backup at `/roms2/ports/mm6-fresh-install-backup-20261103_084253_460951` failed while trying to copy Wine symlinks to the ROM partition. The helper failed closed before deleting any reset targets. Preserve this partial backup; do not treat it as a completed reset. Directory-copy backups are unsuitable for exFAT. Revised backups are uncompressed tar archives, with streamed SHA256/path/type/link verification against source inventories before reset. Nothing is extracted during verification. Each runtime archive contains its source as `payload`; `reset-map.json` maps archive paths back to their original locations. Restore only with explicit user approval and safe review of archive contents and destination paths.

PuTTY 0.79 rejects `-hostkey '*'`; helper uses the observed trusted console fingerprint, overridable with `--host-key`. No credentials belong in this report.

## Host permission issue

Python 3.14 temporary test directories and MSYS Bash signal pipes failed under workspace-write confinement. An authorized unconfined permission-diagnostic run inspected the project `.temp` directory and ancestors, added only the signed-in user's full-control entry on `.temp`, and verified effective rights. No owners or file contents were changed, and no foreign package entries were found. Confined tests still failed; authorized unconfined synthetic tests passed. No further permission changes were attempted.

Report: `C:\src\r36s-port-mm6-permission-recovery\acl-report-c7ed325c7fc34255b0ee240a87e6c1ca.jsonl`.

Optional recovery command (restores the original Windows permissions, not game state):

```powershell
pwsh -NoProfile -File 'C:\src\r36s-port-mm6-permission-recovery\acl-backup-f2f79efb842d41bd90edc9e518111677.json.ps1' -Path 'C:\src\r36s-port-mm6\.temp' -AllowRoot 'C:\src\r36s-port-mm6' -Restore 'C:\src\r36s-port-mm6-permission-recovery\acl-backup-f2f79efb842d41bd90edc9e518111677.json'
```

## User validation

Only the user may launch Might and Magic VI from EmulationStation, wait for first-boot prefix creation, and check menu, gameplay, audio, controls, saves and clean exit. No production payload was changed or deployed during this task. The original Windows game directory was not accessed or modified. No Git operations were performed.
