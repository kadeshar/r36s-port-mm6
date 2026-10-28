# Session-local ARM32 ALSA experiment

Unmodified alsa-lib 1.2.8, built with the ARM hard-float glibc 2.31 toolchain
without time64 defines. The build asserts 32-bit time_t, a 132-byte sync_ptr
and SNDRV_PCM_IOCTL_SYNC_PTR == 0xc0844123 (instead of 0xc0884123).

The bundled library is selected through the session-local Box86 `LD_LIBRARY_PATH`.
A rebuild belongs in a disposable `.temp/` toolchain and must update the pinned
runtime manifest. No system library, configuration, or kernel replacement is
performed by this port.
