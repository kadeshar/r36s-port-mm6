#!/bin/bash
# Resolve the physical viewport, not the fixed 640x480 Wine desktop.
mm6_valid_display_mode() {
  local w=${1%x*} h=${1#*x}
  [[ $1 =~ ^[1-9][0-9]{2,3}x[1-9][0-9]{2,3}$ ]] &&
    (( w >= 320 && w <= 3840 && h >= 240 && h <= 2160 ))
}

mm6_probe_portmaster_display() {
  local tool="$1/sdl_resolution.aarch64" out rc start_ms mode
  local -a probe_env=(-u LD_PRELOAD)
  [[ -f "$tool" && -x "$tool" ]] || tool="$1/sdl_resolution"
  [[ -f "$tool" && -x "$tool" ]] || return 1
  if [[ $2 == 1 ]]; then
    probe_env+=(-u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm)
  elif [[ ${SDL_VIDEODRIVER:-} == dummy ]]; then
    probe_env+=(-u SDL_VIDEODRIVER)
  fi
  start_ms=$(now_ms)
  out=$(timeout -k 1 2 env "${probe_env[@]}" SDL_KMSDRM_REQUIRE_DRM_MASTER=0 "$tool" 2>/dev/null)
  rc=$?
  disp_probe_ms=$(( $(now_ms) - start_ms ))
  (( disp_probe_ms >= 0 )) || disp_probe_ms=0
  case $rc in
    124|137) disp_probe=timeout; return 1 ;;
    0) disp_probe=invalid ;;
    *) disp_probe=unavailable; return 1 ;;
  esac
  mode='^(Current Display Resolution: )?([1-9][0-9]{2,3})(x|[[:blank:]]+)([1-9][0-9]{2,3})$'
  [[ $out =~ $mode ]] || return 1
  local candidate="${BASH_REMATCH[2]}x${BASH_REMATCH[4]}"
  mm6_valid_display_mode "$candidate" || return 1
  disp_res=$candidate disp_src=portmaster disp_probe=ready
}

mm6_detect_display() {
  local controlfolder=$1 knulli=$2 override=$3 sys=${4:-/sys} file raw mode
  disp_res=640x480 disp_src=default disp_probe=missing disp_probe_ms=0
  if mm6_valid_display_mode "$override"; then
    disp_res=$override disp_src=override disp_probe=override
    return
  fi
  mm6_probe_portmaster_display "$controlfolder" "$knulli" && return 0
  # Match the card Weston is configured to use, not another GPU's connector.
  for file in "$sys"/class/drm/card0-*/modes; do
    [[ -r "$file" && -r "${file%/modes}/status" ]] || continue
    [[ $(<"${file%/modes}/status") == connected ]] || continue
    while IFS= read -r raw || [[ -n "$raw" ]]; do
      if mm6_valid_display_mode "$raw"; then
        disp_res=$raw disp_src=drm
        return
      fi
    done < "$file"
  done
  # fb0/virtual_size can describe stacked framebuffers, not visible geometry.
  mode='^([A-Za-z]:)?([1-9][0-9]{2,3}x[1-9][0-9]{2,3})([pi](-[0-9]+)?)?$'
  for file in "$sys"/class/graphics/fb0/{mode,modes}; do
    [[ -r "$file" ]] || continue
    while IFS= read -r raw || [[ -n "$raw" ]]; do
      [[ $raw =~ $mode ]] || continue
      raw=${BASH_REMATCH[2]}
      if mm6_valid_display_mode "$raw"; then
        disp_res=$raw disp_src=fb
        return
      fi
    done < "$file"
  done
  return 0
}
