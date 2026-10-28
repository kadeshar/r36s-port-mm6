# MM6 AUDIO ON freeze — approved repair plan

Status: local diagnostic milestone completed and statically validated, not a proven freeze fix. Nothing deployed. Approved 2026-10-28. Console deployment, game testing, process termination, and intrusive live attachment need separate authorization. User alone launches/tests MM6.

## Local recovery implementation and source follow-up

Implemented identity-aware dead-leader recovery in [run-game.sh](<../sdcard/ports/mm6/scripts/run-game.sh#L248-L301>), with [synthetic lifecycle coverage](<../tests/test_game_lifecycle.py>). Latest full suite: 44 tests, 43 passed, one host-symlink skip; layout 6/6 and runtime verification 10/10. No deployment. Existing session-scoped cleanup is now reached on zombie/dead leader instead of an endless kill-0 wait; this is recovery, not the initiating crash fix.

[Detailed source analysis](<BOX86-EXCEPTION-ANALYSIS.md>) verifies that Wine8 breakpoint-address normalization can turn the bridge's normally saved guest EIP +B into the reported address +A. Therefore the bridge-near exception does not prove XCheckIfEvent/metadata execution is broken. Next root-cause evidence must capture original trap origin/code plus guest flags/registers at the exception boundary, requiring a specifically authorized future user-launched diagnostic session. No speculative runtime patch or blanket SIGTRAP suppression.

## Update after authorized capture: 2026-10-28 12:12 UTC

The [new session 61863 capture](<diagnostics/2026-10-28-audio-on-freeze/session-61863-debugger.md>) changes the immediate priorities. Its leader was already a zombie following unhandled exception 0x80000003, while audio workers survived. Both debugger samples found the three inspected Box86 protection/block locks unlocked. The exception address maps inside a native-call bridge whose target is `my_XCheckIfEvent`; this is a location, not yet the initiating cause.

Next: (1) implement/test identity-aware zombie-leader detection in the launcher so this partial crash triggers session cleanup rather than indefinite kill-0 waiting; (2) investigate exact-build XCheckIfEvent callback/bridge and trap forwarding and capture bounded guest context at the exception boundary in a future user-launched run. Do not deploy an abandoned-mutex fix based on this sample. Generic post-freeze backtraces cannot recover the dead main thread. Agent detached successfully and left the session running; no deployment or termination.

## Earlier session 134779: evidence and interpretation

User confirmed AUDIO OFF works normally; AUDIO ON freezes intermittently in main menu, loading, or gameplay. Current freeze is in the main menu. Read-only SSH identified PID 134779, audio=alsa, overlay=3, DSOAL/WinMM plus MSS32/Audiere, WineALSA, legacy ARMHF ALSA, two PCM descriptors and two audio timer threads. Watchdog CPU deltas show no main-thread progress while timers remain active. Memory available was about 274 MiB; the game had no swap residency.

The existing deployed watchdog independently attached GDB at 09:46:47; this investigation only read its output. Main-thread ARM/JIT unwinding is incomplete; comparator compositor attachments were denied despite rc=0. No specific current mutex or lock cycle is proven. ALSA zero appl_ptr and negative delay must be compared with healthy dmix behavior, not treated alone as proof of starvation or ABI failure. RK817 is actually card 0.

Historical source-level lock faults are relevant, but previous unsafe recovery shims, Pulse experiments, and performance-regressing signal-safe builds must not be blindly repeated. Leading hypothesis: audio activity triggers Wine/Box86 synchronization failure. Secondary: dual-stream/ALSA interaction. Not currently a save corruption diagnosis.

Preserved [historical evidence](<diagnostics/2026-10-28-audio-on-freeze/existing-evidence.txt>) identifies loaded Box86 SHA256 5870bf87c45051b1eb98f461a81de88f7c3c88e399e9810c093179d91a2fd013, GNU build ID 27f2d0f0aca2abec0c17e3dff737a6961db25341. This matches the production pin in [runtime-lock.json](<../sdcard/ports/mm6/runtime-lock.json>); it is not evidence that an old experimental runtime is currently loaded.

## Ordered work

1. Preserve existing bounded logs/dumps locally; record user outcome, session identity, hashes and timestamps in [memory.md](<../memory.md>). Do not copy saves, assets, full environments, cookies or memory dumps. Do not stop the session merely to investigate it.
2. Harden [freeze-watch.sh](<../sdcard/ports/mm6/scripts/freeze-watch.sh>): profile-correct labels, passive default, explicit opt-in for intrusive game-only debugger capture, starttime checks, honest permission/unwind errors, bounded logging and retention. Static menu means suspected stall, never auto-kill. Prefer existing presentation telemetry, with bounded fallback; presentation is not proof of responsiveness.
3. Harden [run-game.sh](<../sdcard/ports/mm6/scripts/run-game.sh>): reject invalid audio modes, require and verify selected registry profile before registry_ready, hash volatile DLL/config after staging, capture/restore Playback state in both modes with cleanup installed before mixer mutation. If state cannot be captured, leave mixer untouched. Keep renderer, audio architecture, dynarec flags, saves and volatile new.lod behavior unchanged.
4. Obtain usable thread wait information with exact runtime symbols. Current abbreviated backtraces cannot justify a runtime patch. Future debugger work requires specific permission, no calls into target, no lock/register changes, no broad process selection; confirm detach. Do not substitute historical fixed addresses for current symbol resolution.
5. Follow evidence, one variable per candidate:
   - **Box86 lock/signal fault:** locate exact source/build; distinguish self-acquisition, dead owner, lock-order inversion and Wine waits. Review deferred allocation registration, nesting, signal reentry and fork semantics. Prepare minimum correct source fix and regression coverage; no mutex-memory clearing/shim. Do not merely restore historical patched binary; its tested profile regressed performance.
   - **ALSA/dual-stream fault:** compare healthy/frozen route/format/buffer/library ABI. Only then test session-private restrictive dmix IPC with same 44100 Hz, 1024 period, 4096 buffer initially. Two streams must share one mixer; no conflicting exclusive hardware opens. Device discovery must reject ambiguity. Native PCM-open proof is not Wine playback proof. Any console executable probe stays user-run.
   - **Other evidence:** user-run AUDIO ON / overlay OFF comparison, changing nothing else. Investigate input versus renderer progress. No musicflag=0 or asset/DLL removal; history records splash deadlock.
6. Validate locally using synthetic/static checks only: full unittest discovery, layout suite, Bash/Python syntax, JSON/XML parsing, manifest pins and payload allowlist. Tests cover invalid profiles, failed registry imports, mixer recovery/early exits, log limits, stale PIDs, denied debugging and idle menus. Do not execute Wine/Box86/game/real launcher.
7. After explicit deployment request and user exit, deploy only approved port-owned files from `C:\src\r36s-port-mm6\sdcard\ports\mm6\` to `/roms2/ports/mm6/`, excluding gamedata and saves. Verify hashes/syntax and retain rollback copies; no game launch. Binary changes require SHA256/size pins and reproducible provenance. No ZIP or alternate launcher.
8. User tests each candidate with unchanged overlay and comparable scene: menu dwell, repeated load, gameplay, music transitions, normal exit. First freeze fails candidate; retain evidence and authorize rollback. Record each result and rejected approach newest-first in memory.

## Earlier local milestone results (superseded by updates above)

- Implemented local setup/watcher hardening and tests. Final suite: 33 tests, 32 passed, one skipped because host Git Bash does not create real symlinks. Dedicated layout suite: 6/6 passed. Manifest verifier: 10 artifacts ready. Shell/Python syntax and JSON/XML/payload allowlist checks are included. Executable runtime behavior remains untested by the agent.
- Registry parser tests stub timeout/runtime execution and RLIMIT_FSIZE (Git Bash cannot set that Linux limit). Mixer tests stub amixer and exercise capture failure, per-channel restoration, early exit and TERM. No real mixer or game calls occur.
- Watcher intentionally uses telemetry metadata instead of screenshots. Without telemetry, audio-active/main-thread-stalled freezes may require manual passive capture; idle CPU alone cannot reliably recognize them. Existing historical flat dumps are not deleted by new retention limits. These are explicit limits, not evidence that the freeze is solved.
- Deployed Box86 is verified by hash/build ID. Historical local source identifies signal-handler `unlockMutex()` then `getProtection()` as a relevant investigation point, but the exact source/build correspondence and current lock state are not proven. No source/runtime patch or manifest change was made.
- Next requested authorization should be **a bounded diagnostic attachment to the current frozen MM6 process**, after re-discovering PID/starttime and confirming it is still the user's hung session. Capture ARM registers/wait addresses and targeted Box86 symbols with matching build information, no core dump, no target calls/writes, then detach. Generic `thread apply all bt` alone has already failed to unwind the important frames and must not be repeated as the sole diagnostic. If attachment permission is not granted, stop at this documented milestone; do not deploy a speculative fix.
- Deployment of the two modified scripts is separate and optional at this stage; the live frozen session must not be overwritten or restarted to obtain evidence. Current game process was not terminated by the agent.

## Completion criteria

Three user-run AUDIO ON sessions including at least one 30-minute run with music and effects together. No freeze/crash, severe frame-time stalls/teleportation, or cleanup failure. Compare same-scene performance against AUDIO OFF; preserve OFF as fallback. Do not call AUDIO OFF or untested local diagnostic changes the completed audio fix.

## Boundaries

No original-install or console gamedata/save modifications. No Git operations. No system libraries/daemons/mixer resets. No unsafe dynarec flags, Pulse retry, abandoned mutex shim or too-small DSOAL source pool. Keep 640x480/GDI/30 FPS/Weston DRM GL. Diagnostic fields are additive; existing disabled/alsa menu format stays unchanged, diagnostics opt-in is session-local. Deployment, live attachment and console testing are not implied by local plan approval.
