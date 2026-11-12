# MM6 console cover

## 2026-11-11 reference comparison

Read-only SSH inspection confirmed both user-approved reference covers are wide **1795 x 589** banners with prominent game titles:

- Gothic II: `/roms2/ports/images/Gothic-II-R36S-image.png`; EmulationStation `image` and `thumbnail` both select it.
- Star Wars Rebellion: `/roms2/ports/rebellion/cover.png`; EmulationStation `image` and `thumbnail` both select it.
- MM6 previously selected `/roms2/ports/images/Might and Magic VI-image.png`, a 640 x 480 gameplay screenshot. The old packaged `cover.png` was a 256 x 256 circular dragon icon.

The new `sdcard/ports/mm6/cover.png` uses the same 1795 x 589 banner dimensions. It combines classic dragon artwork with the existing MM6 title logo; no AI-generated artwork or other-port asset is included. The full-height background is horizontally cropped before proportional resizing; the dragon and title remain visible. Output is actual RGB PNG, without transparency or reliance on a format/extension mismatch.

## Asset provenance

- Public GOG store page: https://www.gog.com/en/game/might_and_magic_6_limited_edition
- Dragon background: https://images.gog-statics.com/711d5dd6f0a15d209c86967af13a1ee4954cbf7a48acd1d56f27457f4f53f7a1.jpg
  - Original: 2560 x 670; SHA-256 `e29df176214f5c817b2f855a0a02b66dd882e6a20b623d78d87c8ad5af579d8c`.
  - Crop `(0, 0, 2042, 670)`, resize to 1795 x 589.
- Existing console title logo: `/roms2/ports/images/Might and Magic VI-marquee.png`.
  - Original: 400 x 110; SHA-256 `1ffdb67a6acd811319f19c84385f5aa4fd6860ac82e3d3fe596055220d42f822`.
  - Resize to 820 x 226, composite at `(55, 174)` with a soft dark shadow.
- New cover SHA-256: `b50ba8f50d567427d32787d56652f0253eb058b9c7265453f88530137c25fa89`.

Artwork remains subject to its respective owners' copyright. A public store image is not an open-source license; confirm redistribution permission before public release. The original game directory was not accessed or modified.

## Metadata and manual installation

PortMaster `port.json` continues to identify `cover.png` as the cover and `screenshot.jpg` as the gameplay screenshot. Packaged `gameinfo.xml` selects `./cover.png` for both image and thumbnail. Gameplay media is preserved.

Deployed on 2026-11-11; see memory.md for verified backups and hashes. Copy these local files if installing manually:

- `sdcard/ports/mm6/cover.png` -> `/roms2/ports/mm6/cover.png`
- `sdcard/ports/mm6/gameinfo.xml` -> `/roms2/ports/mm6/gameinfo.xml`

For an already-installed EmulationStation entry, copying `gameinfo.xml` alone does **not** update `/roms2/ports/gamelist.xml`. With EmulationStation stopped normally, back up that gamelist and change only MM6's `image` and `thumbnail` fields to `./mm6/cover.png`. Remove MM6's separate marquee reference, since this theme overlays that logo on the banner's embedded title. Preserve the description, play history and every other entry. For the live deployment we instead kept all gamelist paths unchanged, replaced MM6's selected image/thumbnail artwork with the banner, and replaced its marquee artwork with a transparent 400 x 110 PNG after backing up the originals. This avoids live XML edits while suppressing the duplicate title. Restart/reload EmulationStation afterward and check title readability, scaling and thumbnail appearance on the console. Do not edit a live gamelist that EmulationStation may overwrite on exit.

The user performs console visual verification; no game launch is required to inspect the cover. Runtime, logging, gamedata and saves are unchanged.
