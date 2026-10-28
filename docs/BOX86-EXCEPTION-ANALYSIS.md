# MM6 AUDIO ON breakpoint exception: source analysis

Date: 2026-10-28. Local/offline analysis following the authorized [session 61863 capture](<diagnostics/2026-10-28-audio-on-freeze/session-61863-debugger.md>). No new console access, attachment, game launch, deployment, or runtime replacement during this analysis.

## What is now fixed locally

[run-game.sh](<../sdcard/ports/mm6/scripts/run-game.sh>) previously waited solely on `kill -0`. A zombie thread-group leader with live audio workers keeps that check successful indefinitely. The launcher now:

- Chooses only an MM6 process in the process group/session created for this launch, rather than the first global process-name match.
- Records PID, starttime, PGID and SID, revalidates before publishing the emergency-exit identity, and monitors all those fields plus command name.
- Detects Z/X/x leader states, disappearance, changed identity and unreadable identity separately. Sleep/running/uninterruptible/stopped states are not treated as dead.
- Logs elapsed time and termination reason. For a dead/unverifiable leader, returns nonzero through the existing prefix/session cleanup instead of waiting forever.

This is recovery from a partially exited game, **not a correction to the initiating exception**. A zombie leader alone does not establish the guest exception or full process exit status. Cleanup still uses the existing Wine-prefix and child-process routines; no new global signal mechanism or live-stall auto-kill was introduced.

[Lifecycle tests](<../tests/test_game_lifecycle.py>) exercise only extracted helpers/monitor code with synthetic process records and stubbed side effects. They cover PID reuse, foreign sessions, malformed stat records, comm names with parentheses, dead leaders, stopped live leaders, unreadable/disappeared processes, and entry to cleanup with failure status. They do not execute the launcher or real cleanup.

## Production artifact provenance

The captured SHA-256 `5870bf87c45051b1eb98f461a81de88f7c3c88e399e9810c093179d91a2fd013` is attributed by PD2's [runtime manifest:33–44](<C:/src/r36s-port-projectdiablo2/runtime-manifest.json#L33-L44>) to Box86 0.3.9-fa59e74, size 27,311,020 bytes, Pi-Apps-Coders package `box86-generic-arm_0.3.9+20250213T063429.fa59e74-1_armhf.deb` and upstream commit fa59e74. Historical MM6 memory records the matching fa59e748 banner.

That is an artifact attribution, not a bit-for-bit build reproduction. The preserved local source tree contains later experimental changes, so its directory name must not be treated as proof that it exactly produced the loaded binary. Relevant bridge/trap mechanisms were cross-checked against upstream fa59e748 instead. No binary pin was changed.

## Why the bridge address is not enough to blame XCheckIfEvent

Captured bridge bytes at 0x40140740:

```text
Offset  Bytes                 Meaning
+0      cc                    Box86 bridge INT3 marker
+1..2   53 43                 SC signature
+3..6   4c 01 98 62           wrapper 0x6298014c (iFEpppp)
+7..A   28 08 9b 62           target 0x629b0828 (my_XCheckIfEvent)
+B      c3                    guest return
```

Reported Wine exception address 0x4014074A is offset +A: the final target-pointer byte, not the INT3 opcode or RET. This is not proof that metadata was executed.

Upstream [Box86 bridge dispatch](https://github.com/ptitSeb/box86/blob/fa59e748/src/dynarec/dynarec_arm_00.c#L1668-L1733) recognizes the SC signature, consumes the two pointers, stores guest EIP at +B before calling the native wrapper, and handles ordinary INT3 separately. The [interpreter bridge implementation](https://github.com/ptitSeb/box86/blob/fa59e748/src/emu/x86int3.c#L70-L85) and its [native call/ordinary-trap separation](https://github.com/ptitSeb/box86/blob/fa59e748/src/emu/x86int3.c#L356-L365) follow the same distinction. Thus bridge-near EIP can simply describe the saved native-call context.

Upstream Wine 8.0 [setup_exception_record](https://github.com/wine-mirror/wine/blob/wine-8.0/dlls/ntdll/unix/signal_i386.c#L1402-L1409) initializes ExceptionAddress from incoming EIP. Its [trap_handler breakpoint case](https://github.com/wine-mirror/wine/blob/wine-8.0/dlls/ntdll/unix/signal_i386.c#L1946-L1984) **subtracts one** for x86 breakpoint trap 3 before reporting EXCEPTION_BREAKPOINT. Therefore incoming EIP +B (0x4014074B) can produce the exact reported +A (0x4014074A) without metadata execution. The later [setup_raise_exception context adjustment](https://github.com/wine-mirror/wine/blob/wine-8.0/dlls/ntdll/unix/signal_i386.c#L1437-L1446) changes CONTEXT Eip, not ExceptionAddress; it must not be counted as a second address decrement.

This verifies the upstream explanation, not the actual incoming registers or signal origin in session 61863. Exact deployed Wine module correspondence remains to be checked before changing behavior.

## Trap and callback paths to distinguish

- [Box86 SIGTRAP conversion](https://github.com/ptitSeb/box86/blob/fa59e748/src/libtools/signals.c#L673-L677) maps SIGTRAP to guest TRAPNO=3 and guest EIP=si_addr in the shown path. Its [synthetic emit_signal](https://github.com/ptitSeb/box86/blob/fa59e748/src/libtools/signals.c#L1123-L1133) supplies signal code/address without a host ucontext. Original host-versus-synthetic origin and si_code matter.
- `XCheckIfEvent` intentionally calls through a translated guest predicate. Callback reentry is supported by Box86; observing the wrapper address alone does not establish a callback defect, slot exhaustion, lock failure, or audio cause.
- A distinction between a genuine breakpoint and a single-step/trap-flag path may be relevant, but **no captured TF bit or originating emitter proves that hypothesis**. Do not deploy a blanket SIGTRAP suppression or trap-number patch.
- Both observed samples had the inspected Box86 protection/block locks unlocked. Do not restore an abandoned-mutex shim or assume that an earlier transient failure has thereby been excluded.

## Next discriminating diagnostic, not another blind runtime swap

The already-dead leader cannot provide its exception-boundary guest context. In a future user-launched run, after a specific diagnostic arrangement is authorized, capture one bounded relevant exception before the main thread disappears:

1. Revalidate process identity and exact runtime/module build identity; match symbols against the actual loaded ELF.
2. Distinguish host signal handler entry from synthetic `emit_signal`; record Linux TID, Wine thread ID, original signal number/code/address and native caller PC.
3. Record only guest EIP, ESP, EFLAGS (including TF), trap/error numbers, selected bridge wrapper/target and a bounded return-address/context sample. If XCheckIfEvent is involved, capture predicate/argument identity and callback nesting, not full event/game/save content.
4. Do not trace every bridge, stop on all SIGTRAPs, clear locks, change target registers, call target functions, or write full core dumps. Any breakpoint/tracing arrangement needs separate authorization because it affects a live game.
5. Detach/disable the arrangement after the bounded capture and verify every tracer is gone. User performs gameplay; agent never launches the game.

A Wine exception-logging channel alone can show the reported context but may lose original Box86 signal origin, so it must not be sold as sufficient proof. No runtime correction is justified until this distinction is resolved.

## Validation and delivery

Final offline suite: 44 tests, 43 passed, one skipped because host Git Bash does not create real symbolic links. Dedicated layout suite: 6/6 passed. Runtime verifier: 10 artifacts ready. Shell/Python syntax, JSON/XML and exact payload allowlist checks passed in these suites. Bash/synthetic suite required approved unconfined execution because the sandbox blocks signal pipes/scratch fixtures.

After explicit user authorization, only `run-game.sh` was uploaded and atomically installed at `/roms2/ports/mm6/scripts/run-game.sh`. Local/remote SHA256 is `838c9b99f28ad1805d4f6a4f0fef3317796d9e5d21d870ae34f3675596b6d9ca`; remote `bash -n` passed. Rollback is `/roms2/ports/mm6/run-game.sh.rollback.20261028-133505`, outside gamedata. `freeze-watch.sh` was not deployed. Protected gamedata/Saves/saves metadata matched before/after; no game launch or stop by agent.

User-only validation after deployment: normal AUDIO ON launch/play/menu/load/exit, and whether a partial crash returns to EmulationStation with `game_exit reason=leader_dead` and cleanup evidence. A recovered crash is still an AUDIO ON failure, not success.
