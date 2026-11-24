#!/bin/bash
set -u
ulimit -c 0
exec >> "$MM6_PORT/weston-session.log" 2>&1
echo "=== weston-session.sh started: $(date) ==="
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"
ORIGINAL_RUN=${MM6_RUN:?}
[[ $(id -u) == 0 && "$ORIGINAL_RUN" == /tmp/mm6-r36s.* && ! -L "$ORIGINAL_RUN" ]] || exit 2
printf '%s\n' "$BASHPID" > "$ORIGINAL_RUN/adapter.pid"
chmod 644 "$ORIGINAL_RUN/adapter.pid"
ALIAS="/run/mm6-r36s-$BASHPID"
seat_pid=; weston_pid=; app_pid=; alias_mounted=0; alias_created=0; tmp_mounted=0; run_mounted=0; host_run_mounted=0
mm6_game_mounted=0; mm6_saves_mounted=0; MM6_GAME_DIR=; MM6_WORK=

run_as_user() {
  if [[ "${MM6_USER:-}" != "root" && $(id -u) == 0 ]] && command -v runuser >/dev/null 2>&1; then
    runuser -u "$MM6_USER" --preserve-environment -- "$@"
  else
    "$@"
  fi
}

SOURCE_DIR=$(dirname "$0")
last_event_ms=
now_ms() {
  local t
  t=$(date +%s%3N 2>/dev/null)
  [[ "$t" =~ ^[0-9]+$ ]] || t=$(( $(date +%s) * 1000 ))
  printf '%s' "$t"
}
mm6_event() {
  local t e=''
  t=$(now_ms)
  if [[ -n "${last_event_ms:-}" ]]; then e=',"elapsed_ms":'$(( t - last_event_ms )); fi
  last_event_ms=$t
  printf 'MM6_EVENT {%s%s}\n' "$1" "$e"
}

source "$MM6_PORT/scripts/private-namespace.sh" || exit 2

stop_pid() {
 local pid=$1 group=${2:-0}
 [[ "$pid" =~ ^[0-9]+$ && "$pid" -gt 1 ]] || return 0
 if [[ "$group" == 1 ]]; then kill -TERM -- "-$pid" 2>/dev/null || true; else kill -TERM "$pid" 2>/dev/null || true; fi
 for ((i=0;i<60;i++)); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
 if [[ "$group" == 1 ]]; then kill -KILL -- "-$pid" 2>/dev/null || true; else kill -KILL "$pid" 2>/dev/null || true; fi
 wait "$pid" 2>/dev/null || true
}

cleanup() {
 local rc=$?; trap - EXIT INT TERM
 [[ -f "${R:-}/weston.log" ]] && cp "$R/weston.log" "$MM6_PORT/weston.log" 2>/dev/null || true
 stop_pid "$app_pid"
 stop_pid "$weston_pid" 1
 if [[ -n "$weston_pid" ]]; then
  for tty in /dev/tty0 /dev/tty1; do
   [[ -c "$tty" ]] && { printf '\033c' > "$tty"; } 2>/dev/null || true
  done
 fi
 stop_pid "$seat_pid"
 if [[ "$mm6_saves_mounted" == 1 ]]; then umount "$MM6_GAME_DIR/Saves" 2>/dev/null || true; fi
 if [[ "$mm6_saves_mounted" == 2 ]]; then umount "$MM6_GAME_DIR/saves" 2>/dev/null || true; fi
 if [[ "$mm6_game_mounted" == 1 ]]; then umount "$MM6_GAME_DIR" 2>/dev/null || true; fi
 cd / || true
 mm6_namespace_close
 exit "$rc"
}
trap cleanup EXIT INT TERM

[[ ! -e /tmp/.X11-unix/X0 && ! -e /tmp/.X0-lock ]] || exit 2
[[ -c /dev/dri/card0 ]] || exit 2
[[ -e /dev/uinput ]] || exit 2

mm6_namespace_open || exit 2

# Imported game data stays read-only inside this namespace. Runtime-generated
# compatibility files live in volatile work, never in gamedata.
[[ -d "$MM6_PORT/gamedata" && ! -L "$MM6_PORT/gamedata" ]] || exit 2
[[ -f "$MM6_PORT/gamedata/MM6.exe" || -f "$MM6_PORT/gamedata/mm6.exe" ]] || { echo '[MM6] MM6.exe missing from gamedata'; exit 2; }
mkdir -m755 "$R/gamedata"
mount --bind "$MM6_PORT/gamedata" "$R/gamedata" || exit 2
mm6_game_mounted=1
mount -o remount,bind,ro "$R/gamedata" || exit 2
MM6_GAME_DIR="$R/gamedata"
if [[ -d "$MM6_PORT/gamedata/Saves" && ! -L "$MM6_PORT/gamedata/Saves" ]]; then
 mount --bind "$MM6_PORT/gamedata/Saves" "$MM6_GAME_DIR/Saves" || exit 2
 mount -o remount,bind,rw "$MM6_GAME_DIR/Saves" || exit 2
 mm6_saves_mounted=1
elif [[ -d "$MM6_PORT/gamedata/saves" && ! -L "$MM6_PORT/gamedata/saves" ]]; then
 mount --bind "$MM6_PORT/gamedata/saves" "$MM6_GAME_DIR/saves" || exit 2
 mount -o remount,bind,rw "$MM6_GAME_DIR/saves" || exit 2
 mm6_saves_mounted=2
fi

uid=$(id -u "$MM6_USER"); gid=$(id -g "$MM6_USER"); group=$(id -gn "$MM6_USER")
MM6_WORK="$R/mm6-work"
mkdir -m700 "$MM6_WORK"
chown "$uid:$gid" "$MM6_WORK"
echo "[MM6] game_data=$MM6_GAME_DIR work=$MM6_WORK data_ro=1 saves_rw=$mm6_saves_mounted"
mkdir -m1777 /tmp/.X11-unix
ln -s "$W/fonts" /tmp/fonts
ln -s "$W/share" /tmp/share
mkfifo -m600 /tmp/drmpipe; chown "$uid:$gid" /tmp/drmpipe
export FONTCONFIG_PATH="$W/fonts" FONTCONFIG_FILE="$W/fonts/fonts.conf" XKB_CONFIG_ROOT="$W/share/xkb"
export WESTON_DATA_DIR="$W/data" WESTON_LIBEXEC_DIR="$W/libexec"
libweston="$W/lib_aarch64/libweston-14"; modules="$W/lib_aarch64/weston"
export WESTON_MODULE_MAP="drm-backend.so=$libweston/drm-backend.so;gl-renderer.so=$libweston/gl-renderer.so;kiosk-shell.so=$modules/kiosk-shell.so;xwayland.so=$libweston/xwayland.so;"
export LIBSEAT_BACKEND=seatd SEATD_SOCK=/run/seatd.sock
export MM6_XAUTHORITY="$R/xauthority" XAUTHORITY="$R/xauthority"
export XDG_RUNTIME_DIR="$R/wayland"

mkdir -m700 -p "$XDG_RUNTIME_DIR" "$R/bin"
chown "$uid:$gid" "$XDG_RUNTIME_DIR" "$R/bin"

run_as_user python3 -B "$MM6_PORT/scripts/x11_auth.py" --path "$MM6_XAUTHORITY" || exit 2
[[ -f "$MM6_XAUTHORITY" && $(stat -c %a "$MM6_XAUTHORITY") == 600 ]] || exit 2

printf '#!/bin/bash\nexport PATH="%s/bin:$PATH"\nexport XKB_CONFIG_ROOT="%s/share/xkb"\nexec "%s/bin/Xwayland" "$@" -auth "%s/xauthority" -fp built-ins\n' "$W" "$W" "$W" "$R" > "$R/bin/Xwayland"
chmod 700 "$R/bin/Xwayland"; chown "$uid:$gid" "$R/bin/Xwayland"
export PATH="$R/bin:$W/bin:$PATH"
export DISPLAY=:0 WAYLAND_DISPLAY=wayland-mm6

native_search="$W/lib_aarch64:${MM6_HOST_NATIVE_LIBS:-}"
CRUSTY_LIBSDL=$(python3 -B "$MM6_PORT/scripts/graphics_probe.py" --weston "$W" --role sdl --arch aarch64 --search "$native_search") || exit 2
CRUSTY_LIBEGL=$(python3 -B "$MM6_PORT/scripts/graphics_probe.py" --weston "$W" --role egl --arch aarch64 --search "$native_search") || exit 2
export CRUSTY_LIBSDL CRUSTY_LIBEGL
if CRUSTY_LIBGBM=$(python3 -B "$MM6_PORT/scripts/graphics_probe.py" --weston "$W" --role gbm --arch aarch64 --search "$native_search"); then export CRUSTY_LIBGBM; else unset CRUSTY_LIBGBM; fi
if CRUSTY_LIBDRM=$(python3 -B "$MM6_PORT/scripts/graphics_probe.py" --weston "$W" --role drm --arch aarch64 --search "$native_search"); then export CRUSTY_LIBDRM; else unset CRUSTY_LIBDRM; fi

export CRUSTY_NO_LIBINPUT=1 CRUSTY_BLOCK_INPUT=0 CRUSTY_SHOW_CURSOR=1 CRUSTY_WLMODE=0 CRUSTY_WLDISP=wayland-mm6
display_res="${MM6_DISPLAY_RESOLUTION:-640x480}"
if [[ "$display_res" =~ ^([0-9]{3,4})x([0-9]{3,4})$ ]]; then
  _dw=${BASH_REMATCH[1]} _dh=${BASH_REMATCH[2]}
  if (( _dw < 320 || _dw > 3840 || _dh < 240 || _dh > 2160 )); then
    display_res="640x480"
  fi
else
  display_res="640x480"
fi
export MM6_DISPLAY_RESOLUTION="$display_res"
export CRUSTY_RESOLUTION="$display_res"
mm6_event "\"event\":\"display_applied\",\"viewport\":\"$display_res\",\"game_desktop\":\"640x480\""
export MM6_NATIVE_LIBS="$W/lib_armhf/extra_wayland:$W/lib_armhf:/usr/local/lib/arm-linux-gnueabihf:/usr/lib/arm-linux-gnueabihf:/lib/arm-linux-gnueabihf:/usr/lib32"
export MM6_NATIVE64_LIBS="$W/lib_aarch64:/usr/local/lib/aarch64-linux-gnu:/usr/lib/aarch64-linux-gnu:/lib/aarch64-linux-gnu"

xwayland_gl=
host_gl=$(LD_LIBRARY_PATH="$W/lib_aarch64" "$W/tools/findlib" libGL.so.1)
if [[ -z "$host_gl" ]]; then
 xwayland_gl="$W/lib_aarch64/graphics/mesa_x11_stub"
fi

export MM6_NATIVE_PRELOAD=
preload="$W/lib_aarch64/graphics/crusty_gbm/libcrusty.so"
backendlib="$W/lib_aarch64/graphics/crusty_gbm"
weston_args=(-B drm --drm-device card0 --renderer=gl)

export MM6_CRUSTY_SDL="$(LD_LIBRARY_PATH="$MM6_NATIVE_LIBS" "$W/tools/findlib32" libSDL2-2.0.so.0)"
export MM6_CRUSTY_EGL="$(LD_LIBRARY_PATH="$MM6_NATIVE_LIBS" "$W/tools/findlib32" libEGL.so.1)"
export MM6_CRUSTY_GBM="$(LD_LIBRARY_PATH="$MM6_NATIVE_LIBS" "$W/tools/findlib32" libgbm.so.1)"
export MM6_CRUSTY_DRM="$(LD_LIBRARY_PATH="$MM6_NATIVE_LIBS" "$W/tools/findlib32" libdrm.so.2)"

SDL_VIDEO_EGL_DRIVER="$CRUSTY_LIBEGL" LD_LIBRARY_PATH="$backendlib:$W/lib_aarch64" LD_PRELOAD="$preload" "$W/seatd" -g "$group" -l error & seat_pid=$!
for ((i=0;i<50;i++)); do [[ -S "$SEATD_SOCK" ]] && break; kill -0 "$seat_pid" 2>/dev/null || break; sleep 0.1; done
[[ -S "$SEATD_SOCK" ]] || exit 2

printf '[core]\nxwayland=true\n[output]\nname=DSI-1\nscale=1\nx11-wm-class=MM6.exe,mm6.exe,explorer.exe,Explorer.exe,wine,Wine\nx11-wm-name=Might and Magic,MM6,Wine desktop,Default,explorer.exe\n[output]\nname=DPI-1\nscale=1\nx11-wm-class=MM6.exe,mm6.exe,explorer.exe,Explorer.exe,wine,Wine\nx11-wm-name=Might and Magic,MM6,Wine desktop,Default,explorer.exe\n[output]\nname=HDMI-A-1\nscale=1\nx11-wm-class=MM6.exe,mm6.exe,explorer.exe,Explorer.exe,wine,Wine\nx11-wm-name=Might and Magic,MM6,Wine desktop,Default,explorer.exe\n[output]\nname=eDP-1\nscale=1\nx11-wm-class=MM6.exe,mm6.exe,explorer.exe,Explorer.exe,wine,Wine\nx11-wm-name=Might and Magic,MM6,Wine desktop,Default,explorer.exe\n[input-method]\npath=\n[xwayland]\npath=%s/bin/Xwayland\n' "$R" > "$R/weston.ini"
chmod 600 "$R/weston.ini"; chown "$uid:$gid" "$R/weston.ini"
cd "$W" || exit 2

mkdir -m700 "$R/compositor-runtime"
setsid env -u DISPLAY -u WAYLAND_DISPLAY XDG_RUNTIME_DIR="$R/compositor-runtime" \
 SDL_VIDEO_EGL_DRIVER="$CRUSTY_LIBEGL" CRUSTY_SHOW_CURSOR=0 XWAYLAND_LD_LIBRARY_PATH="$xwayland_gl:$backendlib:$W/lib_aarch64" \
 LD_LIBRARY_PATH="$backendlib:$W/lib_aarch64" LD_PRELOAD="$preload" "$W/wp_weston" -c "$R/weston.ini" \
 "${weston_args[@]}" --shell=kiosk-shell.so -i0 -Swayland-mm6 --xwayland > "$R/weston.log" 2>&1 & weston_pid=$!

ready=0
for ((i=0;i<150;i++)); do
 if [[ -S /tmp/.X11-unix/X0 ]]; then ready=1; break; fi
 kill -0 "$weston_pid" 2>/dev/null || break; sleep 0.1
done
if [[ "$ready" != 1 ]]; then
 cp "$R/weston.log" "$MM6_PORT/weston.log" 2>/dev/null || true
 exit 2
fi

chgrp "$gid" /tmp/.X11-unix/X0 && chmod 660 /tmp/.X11-unix/X0 || exit 2
if [[ "${MM6_USER:-}" != "root" && $(id -u) == 0 ]] && command -v runuser >/dev/null 2>&1; then
  timeout --kill-after=5 35 runuser -u "$MM6_USER" --preserve-environment -- python3 -B "$MM6_PORT/scripts/x11_probe.py" || exit 2
else
  timeout --kill-after=5 35 python3 -B "$MM6_PORT/scripts/x11_probe.py" || exit 2
fi

# Startup menu (overlay & controller selection)
menu_selection=$(run_as_user env DISPLAY=:0 XAUTHORITY="$MM6_XAUTHORITY" python3 -B "$MM6_PORT/scripts/start_menu.py")
menu_rc=$?
if [[ "$menu_rc" == 10 ]]; then
  echo "[MM6] Startup menu cancelled by user"
  exit 0
fi

menu_fps="0"
menu_ctrl="auto"
if [[ "$menu_rc" == 0 ]]; then
  for token in $menu_selection; do
    case "$token" in
      fps=*)     menu_fps="${token#fps=}" ;;
      ctrl=*)    menu_ctrl="${token#ctrl=}" ;;
    esac
  done
  echo "[MM6] Menu selected: perf_overlay=$menu_fps ctrl=$menu_ctrl"
else
  echo "[MM6] Menu failed (rc=$menu_rc); using defaults: overlay=0 ctrl=auto"
fi

# Export environment for run-game.sh
export MM6_CRUSTY_SDL MM6_CRUSTY_EGL MM6_CRUSTY_GBM MM6_CRUSTY_DRM
export MM6_NATIVE_LIBS MM6_NATIVE_PRELOAD
export MM6_AUDIO_MODE="alsa" MM6_FPS_MODE="$menu_fps"
export MM6_CONTROLLER_MODE="$menu_ctrl"
export MM6_DISPLAY_RESOLUTION="$display_res"
export MM6_PORT_VERSION="${MM6_PORT_VERSION:-1.0-test.1}"

run_as_user env MM6_AUDIO_MODE="alsa" MM6_FPS_MODE="$menu_fps" \
  MM6_CONTROLLER_MODE="$menu_ctrl" \
  MM6_DISPLAY_RESOLUTION="$display_res" MM6_PORT_VERSION="$MM6_PORT_VERSION" \
  MM6_GAME_DIR="$MM6_GAME_DIR" MM6_WORK="$MM6_WORK" bash "$MM6_PORT/scripts/run-game.sh" & app_pid=$!
wait "$app_pid"
rc=$?
exit "$rc"
