# MM6 protection-lock source candidate — isolated test deployment, not release

## Status and evidence boundary

Local implementation requested after the [LOAD freeze capture](<diagnostics/2026-10-28-audio-on-freeze/session-344080-load-lock.md>). The user explicitly authorized an isolated console test after source validation. No agent game launch/stop, save/game-data edits, system-package installation or Git operation. Production payload/runtime and controller changes remain untouched.

## Isolated deployment (2026-10-29 18:19 UTC)

- Console launcher updated SHA256 `aab34b6e7c9329f4e54607bc32694f9239aa8c3d49fa1ce8bf67cd2001fe228a`; rollback `/roms2/ports/Might and Magic VI.sh.rollback.20261029-181917` with prior SHA `e8ab3f0cad60cd04ecfe0f1138017425d65908efc2453b4bd5864b33d8eb0386`.
- Candidate installed only at `/home/ark/.local/share/mm6-r36s/box86-prot-candidate-c56a7b9e1f0c`, SHA256 `c56a7b9e1f0cb63b867ed119a2b757bc48adc0967ecab1b677ee656455239584`. Launcher selects it by exact executable path/hash marker only when present. The shared Diablo Box86 and `/roms2/ports/mm6/runtime/box86` remained the production SHA `5870bf87...`; no runtime manifest replacement.
- Remote syntax/hash checks passed, no MM6 process was active, and protected gamedata/Saves/saves metadata matched before/after. User-only AUDIO ON → LOAD → play/exit/relaunch validation is pending. Rollback is explicit and candidate has not been claimed stable.

The live observation establishes two threads waiting on a persistent protection mutex with lock word2 and owner/users0. It does **not** establish which source instruction initiated the condition. Upstream ERRORCHECK pthread acquisition/release has separate lock-word and owner bookkeeping. Box86 signal entry attempts pthread unlock before inspecting protection metadata; signal interruption in those transitions is a plausible failure mechanism. Replacing only the protection lock with one atomic owner word removes that split-publication window. This is a bounded experimental improvement, not a proven hardware freeze cure.

**Release remains blocked by unresolved signal/tree consistency and hardware validation**, even if compilation and these tests succeed. A signal can still release ownership during a partially completed tree mutation or arena publication; a nonlocal exit can abandon that mutation. Atomic ownership is NOT a transaction protocol. Do not copy this candidate to the SD payload or recommend it as a stable replacement.

## Reproducible inputs

- [Upstream commit](<https://github.com/ptitSeb/box86/tree/fa59e748f91cee8542cfc996214bc4d582e4d6dd>): `fa59e748f91cee8542cfc996214bc4d582e4d6dd`.
- [Pinned source archive](<https://codeload.github.com/ptitSeb/box86/tar.gz/fa59e748f91cee8542cfc996214bc4d582e4d6dd>): 3,522,734 bytes, SHA256 `ed172675183984cc8d65d3fb8f795c32aae3d85a05511f0f22524cda8f801a26`.
- [Preparation recipe](<../tools/prepare_box86_prot_candidate.py>) refuses unexpected patch contexts and externally edited changed files. [Source verifier](<../tools/box86_prot_candidate/verify_source.py>) compares all 1,237 prepared source files with the archive plus intended transformations, including current header/recipe. It runs before native tests and build.
- Changed-file/patch hashes: [generated provenance](<../.temp/box86-prot-candidate/source-provenance.json>). Unified source patch: [experimental patch](<../.temp/box86-prot-candidate/protection-owner-candidate.patch>). These generated files remain disposable; the pinned recipe and test sources are permanent.
- Cross compiler: Zig0.15.2 x86_64-linux from the [official index](<https://ziglang.org/download/index.json>), archive SHA256 `02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239`, 53,733,924 bytes. Explicit [developer-only fetch script](<../tools/box86_prot_candidate/fetch_compiler.sh>) downloads/extracts locally under `.temp`; never called by the launcher. A historical compiler path from the other port was discovered but subsequently unavailable; no successful build relied on that path.

## Changes and rationale

1. [Protection owner primitive](<../tools/box86_prot_candidate/mm6_prot_lock.h>): lock-free 32-bit atomic CAS, one nonzero Linux TID as the entire lock state. Acquire/release ordering; owner-checked suspend returns a restore token. Normal signal return reacquires only with that token; abandonment does not resurrect a lock. No raw pthread-internal writes, repair thread, cached TID, or global custom-lock conversion. Unexpected same-owner recursion fails closed rather than falsely succeeding and later releasing an outer critical section. Failure diagnostic exits190; that is not graceful game recovery.
2. `customMalloc` arena registration is deferred while the protection owner already owns the lock. A completed protection operation drains pending arenas, snapshotting each under the existing allocator mutex. Both tree publications must succeed before committing the cursor. Failure exits instead of marking partial publication complete. Interruption mid-publication is still a release gate, not silently claimed solved.
3. Publication ranges cover whole pages, with overflow guards. The cursor uses compare-exchange so a nested handler drain cannot double-advance or rewind it after the trees are already consistent. Child-atfork reinitializes ownership, not the inherited registration cursor, preventing unconditional replay of RW attributes over inherited protection changes.
4. Candidate signal restore takes protection then allocator lock when both were suspended, matching the normal drain lock order. Other upstream context/pthread lock ordering remains outside this patch's demonstrated safety envelope.
5. The reference-map test exposed a separate one-line upstream `rb_unset` defect: if removal begins inside the predecessor and extends beyond its end, the surviving left predecessor was not trimmed. Example `[100,200)=1`, `[250,300)=2`, remove `[150,280)`: address175 must become unmapped. Added `prev->end = start` on that fallthrough path. This is independently justified by the test, not evidence it caused the console freeze.
6. Build-only CMake revision commands use an explicit experimental revision instead of invoking Git. Upstream `NOGIT` alone did not remove those commands. The build script refuses unprepared source containing the Git command.

No modifications to production dynarec settings, renderer, audio DLLs/profiles, launcher or controls. Other mutexes remain pthread. The owner mode is enabled only by an explicit candidate compile definition, `MM6_PROT_OWNER_LOCK`; global `USE_CUSTOM_MUTEX` is forbidden in that mode.

## Validation performed

- New offline Python checks: **9/9**; full repository suite: **53 run, 52 passed, 1 Windows-symlink skip**. Initial confined run failed due to known directory/signal-pipe sandbox boundaries; the exact approved unconfined retry passed.
- Native GCC owner harness: signal injection immediately before/after acquisition/release, normal return and `siglongjmp` abandonment; foreign owner; errno preservation; four-thread 80,000-increment contention; fork TID/reset; rejection of recursive acquire. Expected exit190 diagnostic belongs to a child test. It does not execute/link the Box86 emulator or game.
- Native upstream-tree + actual generated-drain harness: **4,000 set/unset operations checked against a reference map**, **376 tiny synthetic arenas**, forced growth during active draining, parent/color/black-depth/range invariants, a real signal immediately before cursor commit, unaligned >64KiB range publication and inherited cursor across fork. Uses a deliberately small **synthetic allocator**, not the full production allocator. It does not prove arbitrary nested signals or mutation rollback.
- Failures corrected during development: synthetic signal-hook flags were not `volatile sig_atomic_t` (harness timed out); fixture lacked a debug-log stub; the original tree left stale data on partial removal; arena-growth assertion initially did not actually force growth during draining. These failures are not console observations.
- Independent review caught raw-byte rather than page-range publication and reentrant cursor increment; both corrected and exercised by the harness.
- ARMHF cross-build: **successful compile/link/ELF inspection**, never executed. Candidate: 21,525,660 bytes, SHA256 `c56a7b9e1f0cb63b867ed119a2b757bc48adc0967ecab1b677ee656455239584`. ELF is 32-bit ARM EABI5 hard-float, dynamic `/lib/ld-linux-armhf.so.3`; compile target used local Zig0.15.2 with glibc target 2.34. The first 2.17 target linked all objects but lacked time64 symbols; this was a toolchain sysroot issue, not a source compile failure. ARM disassembly contains ARM `ldrex/strex` sequences; undefined-symbol inspection found no external `__atomic_*`/`__sync_*` helpers. This is a distinct toolchain/configuration from production and not a bit-identical rebuild. It is not approved for deployment or execution.

## Remaining promotion gates

- Define and test a safe policy for asynchronous signals during tree mutation/publication and nonlocal exits. Cursor atomicity alone does not prevent replay/overwriting a handler's protection changes if interrupted earlier in publication. Synchronous internal faults cannot be solved merely by masking signals.
- Full allocator integration, failure-injection on each tree update, concurrent allocate/map/unmap stress, arbitrary nested signal tests, and restored multi-lock ordering tests. Disabled-mode integration is inspected, not yet compiler-validated.
- Full allocator integration, failure-injection on each tree update, concurrent allocate/map/unmap stress, arbitrary nested signal tests, and restored multi-lock ordering tests. Disabled-mode integration is inspected, not yet compiler-validated. The successful build used a glibc2.34 cross sysroot and therefore does not establish compatibility with the console's exact production libc; verify ABI/dependencies against the production build toolchain before any promotion.
- Performance: uncached gettid syscalls, allocator-lock acquisition on protection reads, and sched_yield contention can regress Cortex-A35 performance. No FPS/latency/CPU improvement claimed and no benchmark run of the emulator.
- Only after engineering gates: explicit authorization to deploy, preserving current launcher/controller fixes, rollback, and user-only AUDIO ON menu → LOAD → play → exit/relaunch plus performance/audio validation.

## Local commands (no emulator execution)

```text
python -B tools/prepare_box86_prot_candidate.py
python -B -m unittest discover -s tests
```

WSL entry points, run from the workspace:

```bash
bash tools/box86_prot_candidate/run_native_tests.sh
bash tools/box86_prot_candidate/fetch_compiler.sh
bash tools/box86_prot_candidate/build_armhf.sh
```

The scripts never invoke the resulting Box86, Wine, MM6, CTest runtime tests, SSH or SCP. Builds live only under `.temp/box86-prot-candidate`. No ZIP/dist or alternate launcher is produced.
