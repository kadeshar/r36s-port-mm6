# MM6 private PulseAudio 17 runtime (ARM64, dArkOSen/Debian trixie)

Purpose: optional diagnostic path for moving ALSA initialization/mixing out of
the Box86/Wine process. `scripts/audio-pulse.sh --probe` exercises only the
native server/PCM plumbing; current production startup uses the DSOAL/WinMM
path. This is a targeted mitigation, not a verified game-freeze fix.

## Binary provenance

Downloaded with `apt-get download` from the console's configured Debian trixie
repository (`http://deb.debian.org/debian`, main/arm64), without system install:

| Package | Version | DEB SHA-256 |
|---|---|---|
| pulseaudio | 17.0+dfsg1-2+b1 | e0ee9b8ce8053d387a4ce030a2fe68484c96035f1589eb3af6f62e084a36840c |
| pulseaudio-utils | 17.0+dfsg1-2+b1 | 0a617395416f70892ff06fe7c2a6b28db1f66f7fe722f63fd5cc7fb4beba37d1 |
| liborc-0.4-0t64 | 1:0.4.41-1 | e69ee68606246657ff19bfe13058a9aef177e686b97638728f9e0e911af07680 |

Bundled archive: `pulseaudio-17-arm64.tar.gz` (only extracted `usr/` trees).
SHA-256: `fe591c5f6948de976749353e40ec146cbda0576023f5e27d04f942b28f22c91f`.
The probe helper pins this hash and unpacks it on the native Linux state
filesystem. Do not unpack on the console ROM filesystem (exFAT: symlinks may fail).

Other dependencies use the console's existing native ARM64 system libraries.
The archive does NOT bundle libc, a loader or replacement system audio config.
Existing libpulse/libpulsecommon are version 17.0 on this device. Other
firmware must repeat dependency and native readiness checks before use.

## Re-create on Debian trixie ARM64

```sh
mkdir packages extracted
cd packages
apt-get download pulseaudio:arm64 pulseaudio-utils:arm64 liborc-0.4-0t64:arm64
for f in ./*.deb; do dpkg-deb -x "$f" ../extracted; done
cd ../extracted
tar -czf ../pulseaudio-17-arm64.tar.gz usr
sha256sum ../pulseaudio-17-arm64.tar.gz
```

Pin the versions above if newer repository versions exist. A rebuilt tar may
have different metadata/hash; review and update `MM6_PULSE_SHA` in the helper
when deliberately replacing the archive. Debian source packages are
`pulseaudio` and `orc`; obtain the matching source with `apt-get source`
(with deb-src enabled) or Debian's source archive. Preserve bundled notices.

Licensing/copyright is included inside the archive under
`usr/share/doc/{pulseaudio,pulseaudio-utils,liborc-0.4-0t64}/copyright`.
Consult these per-component terms (PulseAudio is principally LGPL-2.1-or-later;
ORC has BSD-style notices). The full package module tree is preserved to keep
loader helper paths intact; only explicit ALSA sink and native Unix protocol
modules are loaded, not default/udev/GStreamer/WebRTC modules.

## Validation performed

- `ldd` resolved all dependencies for pulseaudio, pactl, module-alsa-sink,
  libalsa-util, module-native-protocol-unix and libprotocol-native when using
  the helper's native64 library/module paths.
- `audio-pulse.sh --probe` returned protocol 35, default sink `mm6`,
  module-alsa-sink, s16le stereo 44100 Hz; server stopped on exit.
- Injected readiness-client failure returned failure and stopped/cleaned up
  its server. No Wine or MM6 process was launched by these tests.
- Wine's actual pulse provider, audible game sound, and long-session freeze
  prevention must be verified by the user.
