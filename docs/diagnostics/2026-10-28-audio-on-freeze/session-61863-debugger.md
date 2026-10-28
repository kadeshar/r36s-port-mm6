# Historical diagnostic: session 61863, 2026-10-28

User reported a frozen AUDIO ON game and made it available over SSH after the targeted-debugger request. This record summarizes selected command output, not a full process-memory dump. No game launch, stop/restart, process-memory write, console deployment, original asset/save modification, or Git operation was performed.

## Session identity and pre-attachment observations

- UTC launch event: 12:05:35; identity event 12:05:42.
- Linux game thread-group leader PID 61863; process group/session 61715; `/proc` starttime 572122. AUDIO ON (`alsa`), DSOAL/WinMM, overlay 3, writable volatile new.lod staging.
- At 12:08:36 UTC, before any agent debugger attachment, leader state was `Z` (zombie), `TracerPid: 0`. Eleven other threads remained alive, including two winealsa_timer threads and alsoft-mixer.
- Logs already contained:

```text
wine: Unhandled exception 0x80000003 in thread 104 at address 4014074A (thread 0104), starting debugger...
Call to dlclose(0x4)
Call to dlclose(0x6)
Call to dlclose(0x9)
winedbg detected, not launching it!
```

Wine thread ID 0104 must not be confused with a Linux TID. The evidence establishes an unhandled breakpoint exception and a dead thread-group leader; it does not reconstruct the exact causal ordering of all guest threads.

- Surviving Linux TIDs: 62000, 62011, 62031, 62032, 62033, 62034, 62035, 62040, 62041, 62042, 62043. Watchdog continued logging because kill -0 succeeds for this partially exited process.
- TID 62000 was reading 16 bytes from fd 19, a pipe. Several other workers were in read/select-like syscalls; timer threads still accumulated CPU.

## Bounded debugger captures

Two separate attaches targeted surviving TIDs 62000 and 62043, not the zombie leader. Immediately before each, the leader starttime was checked against 572122, the target Tgid against 61863, and TracerPid against zero. GDB ran with `-nx -nh`, auto-loading disabled, no target function calls, no memory/register writes, no breakpoints, and timeout protection. Each explicitly detached and returned debugger_rc=0.

### Capture 1: TID 62000, 12:09:57 UTC

```text
r0 0x10  r1 0x468f850  r2 0x10  r3 0
r7 0x3  sp 0x7e8846e4  lr 0xf73ee9e7  pc 0xf73f7b48
#3 read() from ARMHF libc
#4 read() at bits/unistd.h:44
#5 my_read() at /github/workspace/box86/src/wrapped/wrappedlibc.c:1948
#6 iFipu() at /github/workspace/box86/src/wrapped/generated/wrapper.c:2959
#7 0xf6fcac3c
```

Unwinding then stopped with the repeated-frame diagnostic; this is not proof of actual stack corruption. Because the leader has exited, GDB exposes the attached LWP as a single-thread inferior; `thread apply all` here did not capture all other LWPs.

Symbols resolved dynamically:

```text
mutex_prot: address 0x62f37b38
mutex_prot:        __lock=0 __count=0 __owner=0 __kind=2 __nusers=0
mutex_blocks:      __lock=0 __count=0 __owner=0 __kind=2 __nusers=0
mutex_dynarec_prot: __lock=0 __count=0 __owner=0 __kind=2 __nusers=0
```

Bridge bytes read from the live mapping:

```text
0x40140740: cc 53 43 4c 01 98 62 28 08 9b 62 c3
```

### Capture 2: TID 62043, shortly after 12:10:20 UTC

```text
info symbol 0x629b0828: my_XCheckIfEvent
info symbol 0x6298014c: iFEpppp
pc 0x797541b4; sp 0x790de778
#0 0x797541b4
#1 0xffffffc0
```

All three locks above again had lock/count/owner/nusers zero and kind 2. This does not exclude an earlier transient lock problem or unrelated locks; it does rule out claiming those locks are currently abandoned/held based on this capture.

The bytes are consistent with a Box86 native-call bridge: `CC SC`, wrapper pointer 0x6298014c, target pointer 0x629b0828, then C3. The reported exception address 0x4014074A lies within this bridge's metadata/return boundary. It is **not** sufficient to call XCheckIfEvent itself defective: bridge state, callback reentry, trap forwarding, and guest context all remain candidate explanations.

## Final detach verification: 12:12:06 UTC

- Every one of the 12 thread status entries had `TracerPid: 0`.
- Leader remained Z; other workers remained sleeping/runnable. No GDB process remained.
- A shell footer in the first capture had an EOF error after successful detach; a trailing CR-only line in the second produced a shell error after debugger_rc=0. These were SSH command transport/footer issues, not GDB attach failures or target failures. Independent read-only verification confirmed detach after each.

## Runtime/deployment identity

```text
Box86 SHA256:
5870bf87c45051b1eb98f461a81de88f7c3c88e399e9810c093179d91a2fd013
Deployed run-game.sh SHA256:
63037ef0abbca8d4be0bbda7d07c897995135dd61b1115d39a1ae3ff21ecc585
Deployed freeze-watch.sh SHA256:
dc99d8c0f321ba4ca3d3db1adee3e6a88b771428aee062e75b0d4c41725314ed
```

The newly prepared local diagnostic scripts are NOT deployed. This session is still the earlier production script version.

## Decisions

1. Distinguish this exception/partially exited process from the earlier session 134779 live-main-thread stall. Do not collapse both into one proven audio mutex defect.
2. Next local lifecycle fix: detect process identity plus leader state Z/X instead of only kill -0; record exception/abnormal-exit evidence and run existing session-scoped cleanup. Cover a zombie leader with live workers synthetically. This prevents a misleading indefinite frozen screen; it does not repair the initiating exception.
3. Next root-cause work: match exact loaded Box86 source/build and inspect XCheckIfEvent callback bridge and SIGTRAP propagation. A bounded capture of guest context at the exception boundary in a future USER-launched run is needed; the already-dead main thread cannot provide that context now. Do not blindly enable global SIGTRAP stops or trace every bridge call.
4. No mutex reset/shim, Pulse retry, runtime replacement, or asset modification is warranted by this evidence. Preserve working AUDIO OFF.
5. Current frozen session remains untouched except for completed temporary debugger pauses. User may authorize exact-session termination, or use the existing emergency exit after evidence collection; no automatic termination performed.
