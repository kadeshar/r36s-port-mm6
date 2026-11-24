# Might and Magic VI — R36S Port (PortMaster)

Port of **Might and Magic VI: The Mandate of Heaven** tailored for the **R36S** handheld retro gaming console (Rockchip RK3326 SoC, 4x Cortex-A35, 1 GB RAM).

The project combines **PortMaster**, the **Westonpack Wayland/X11** compositor, the **Box86 JIT Dynarec** instruction translator, a **Wine 8.0 x86** layer, and **cnc-ddraw** (software GDI DirectDraw).

---

## 🚀 Key Production Features

- **Verified OS Compatibility:** Start menu and launcher verified across ArkOS, dArkOS, and dArkOSen firmware families.
- **Display Detection:** Weston uses DRM/KMS (`card0`) with GL composition. The launcher chooses the physical viewport from a timed PortMaster probe, a connected DRM output, or a visible framebuffer mode, with a 640×480 fallback. The Wine desktop and GDI DirectDraw stay at 640×480 (4:3).
- **CPU Performance Optimization:** Box86 production dynarec settings (`BIGBLOCK=2`, `SAFEFLAGS=1`, `STRONGMEM=0`, `CALLRET=0`) tuned for RK3326 Cortex-A35 cores.
- **RAM Protection:** Reduced swappiness (`vm.swappiness=10`), memory guards, and system buffer cache flushing prevent memory thrashing on slow microSD storage.
- **Full Gamepad Controls (1:1 with OpenEnroth):** Comprehensive controls layout ported directly from the PortMaster OpenEnroth scheme. Left analog stick drives smooth radial mouse cursor navigation; face and shoulder buttons handle exploration, combat, spells, and flight.
- **Working Escape & Menu Navigation:** `SELECT` acts as `ESC` to dismiss dialogs, dialogue trees, shops, and menus, or open Game Options in the field. Additionally, `SELECT + B` serves as a reliable secondary Escape shortcut.
- **Audio Detection:** DirectSound still uses DSOAL and OpenAL Soft through WinMM/ALSA. The launcher uses firmware PulseAudio or PipeWire's Pulse server only after verifying a live sink and both ARMHF ALSA playback paths; otherwise it keeps MM6's legacy time32 ALSA path for RK817. It does not change firmware mixer levels.
- **Themed Start Menu:** X11 start menu with performance overlay and controller setup. Choices persist in `~/.local/share/mm6-r36s`.
- **On-Screen Keyboard (OSK):** Built-in fantasy-styled virtual keyboard for character creation and party generation without physical keyboards. Triggered via **FN + X** (or **SELECT + X**), with direct text injection into Wine.
- **Real-Time Performance Overlay:** In-game HUD showing FPS, frametimes, 1% low, and 0.1% low metrics without affecting game rendering.

---

## 🛠️ Installation on R36S Console

### Required Game Files:
This port requires original game files from **Might and Magic VI: The Mandate of Heaven** (version 1.2 or GOG release).

Buy the original game legally:
- **[Might and Magic 6-pack on GOG](https://www.gog.com/en/game/might_and_magic_6_limited_edition)** — includes Might and Magic 1 through 6.

### Step by Step:

1. Copy the contents of the `sdcard/ports/` directory to the `ports/` directory on your console SD card (`roms/ports/` on primary SD or `roms2/ports/` on secondary SD card):
   ```text
   ports/
   ├── Might and Magic VI.sh
   └── mm6/
   ```
2. Place your original Might and Magic VI game files into:
   ```text
   ports/mm6/gamedata/
   ```
   *(Ensure that `MM6.exe`, `Anims/`, `Data/` [with `icons.lod`, `new.lod`], `Sounds/` [with `Audio.snd` and MP3 music tracks], `MSS32.dll`, and `audiere.dll` are present).*
3. Insert the SD card into your R36S, power on the console, and navigate to the **Ports** section in EmulationStation.
4. Launch **Might and Magic VI**.

---

## 📂 Repository Structure

- **[`AGENTS.md`](AGENTS.md):** Architectural, technical, and operational knowledge base for AI agents and developers (RK3326 SoC specs, runtime stack architecture, rules of code integrity).
- **[`memory.md`](memory.md):** Chronological log of research, diagnostics, and problem-solving (audio missing, black screen, audio underruns, FPS optimizations).
- **[`docs/`](docs/):** Central documentation directory (diagnostic procedures and full port documentation).
- **[`sdcard/ports/`](sdcard/ports/):** Clean distribution files intended to be copied to the console's SD card:
  - `Might and Magic VI.sh` — **Official production launcher** (tested on hardware).
  - `mm6/` — Complete script runtime, compatibility libraries, configuration files, and game wrapper.
- **[`tools/`](tools/):** Build scripts, diagnostic tools, and verifiers.
- **[`tests/`](tests/):** Clean test suite of unit and integration tests.

---

## 🎮 Controls (R36S Gamepad)

The port control scheme is ported **1:1 from PortMaster OpenEnroth** (`openenroth`), tailored specifically for Might and Magic on 4:3 handheld devices. Gamepad inputs are mapped to keyboard and mouse actions using PortMaster's `gptokeyb` and custom input daemons.

### 🖱️ Mouse Navigation
| R36S Button | In-Game Action | Description |
|---|---|---|
| **Left Analog Stick** | Mouse Cursor | Move mouse pointer across menus, inventory, loot, and world view |
| **R1** | Left Mouse Button | Interact, select character/item, cast targeted spell, click UI buttons |
| **R2** | Right Mouse Button | Inspect / identify item, view monster/character details, context help |

### 🧭 Game & Menu Controls (Escape Navigation)
| R36S Button | Keyboard Key | Action |
|---|---|---|
| **Start** | `Enter` | **Toggle Combat Mode** — switch between Real-Time exploration and Turn-Based combat |
| **Select + B** | `Esc` | **Game Options / Escape** — open Game Options, dismiss text box, dialogue, or books (Primary Escape combo) |
| **Select + A** | `Esc` | **Alternate Escape** — alternate one-hand combo to trigger Escape reliably |
| **Select** | `Esc` | **Direct Escape** — tap to dismiss/escape (on firmware supporting tap-on-release) |
| **Select + Y** | `M` | **Automap** — open area map / map book |
| **Select + X** | `H` | **History / Quests** — open quest notes and history log |
| **L3** *(Left Stick Click)* | `Z` | **Quick Reference** — open party stats / character reference screen |

### ⚔️ Party Movement & Character Actions
| R36S Button | Keyboard Key | Action |
|---|---|---|
| **D-Pad Up / Down** | `Up` / `Down` | Move party forward / backward |
| **D-Pad Left / Right** | `Left` / `Right` | Turn party left / right |
| **Right Stick Up / Down** | `PageDown` / `Delete` | Look up / look down |
| **A** | `Space` | **Interact / Search** — search body, open chest, activate door, read sign, talk, or confirm |
| **B** | `A` | **Attack** — attack with sword/bow, shoot arrow, or pass turn in turn-based combat |
| **X** | `X` | Jump over obstacles and terrain hazards |
| **Y** | `Y` | Yell / attract or scatter nearby town residents |
| **L1** | `S` | Cast currently readied spell |
| **L2** *(Hold)* | `LeftShift` | Hold to run |
| **R3** *(Right Stick Click)* | `Ctrl` | Hold to strafe |

### 🕊️ Flight Controls (Active when Fly Spell is Cast)
*Hold **Select** (or the **FN** hotkey) combined with shoulder buttons to maneuver in 3D space:*
| Shortcut | Keyboard Key | Action |
|---|---|---|
| **Select + R2** | `PageUp` | **Fly Up** — ascend higher into the sky |
| **Select + R1** | `Insert` | **Fly Down** — descend towards the ground |
| **Select + L1** or **Select + L2** | `Home` | **Land** — land party safely on the ground |

### ⌨️ In-Game Hotkeys & System Shortcuts
| Shortcut | Action |
|---|---|
| **FN + X** (or **SELECT + X**) | **On-Screen Keyboard (OSK)** — toggle virtual keyboard for character name creation |
| **FN + R1** (or **SELECT + R1**) | **Performance Overlay Level** — toggle in-game performance overlay level (`OFF -> Minimal FPS -> Bar -> Detailed HUD -> Full OSD -> OFF`) |
| **FN + R2** (or **SELECT + R2**) | **Reset Performance Data** — reset frametime graph and performance statistics (`AVG`, `1% LOW`, `0.1% LOW`) |
| **FN + SELECT** | **Emergency Session Exit** — clean signal-based exit to terminate an unresponsive session without data loss |

---

## ☕ Support

If you enjoy this port, you can support its development by buying me a coffee.

<a href="https://buymeacoffee.com/kadeshar"><img src="https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png" alt="Buy Me A Coffee" width="174" height="41"></a>

---

## 📜 Licenses and Credits

### Original Game

Thank you to **New World Computing** and **The 3DO Company** for creating Might and Magic VI: The Mandate of Heaven.

### OpenEnroth

Thank you to **Beniamino**, **Cebion**, and the [OpenEnroth team](https://github.com/OpenEnroth/OpenEnroth.git) for their open-source work and control scheme design for handheld devices.

### Runtime and Porting Components

Thank you to the maintainers and contributors of the components that make this handheld port possible:

- **Westonpack** (Wayland / Xwayland) — MIT License
- **Box86** by Sébastien Chevalier (ptitSeb) — MIT License
- **Wine** — LGPL v2.1+
- **DSOAL** by Chris Robinson and contributors — LGPL v2.1
- **OpenAL Soft** — LGPL v2+
- **cnc-ddraw** by FunkyFr3sh — GNU General Public License v3.0
- **ALSA Library (alsa-lib)** — LGPL v2.1
