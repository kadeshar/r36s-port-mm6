#!/usr/bin/env python3
"""Capture a screenshot of Might and Magic VI running on the R36S console via SSH.

Queries the active mount namespace and Xwayland window tree, then uses ffmpeg
x11grab to capture the native 640x480 DirectDraw/GDI frame buffer directly.
"""

import argparse
import datetime
import os
from pathlib import Path
import subprocess
import sys


def parse_args():
    parser = argparse.ArgumentParser(description="Capture MM6 screenshot from R36S console")
    parser.add_argument("--host", default="192.168.50.135", help="Console IP address (default: 192.168.50.135)")
    parser.add_argument("--user", default="ark", help="SSH username (default: ark)")
    parser.add_argument("--output", "-o", default=None, help="Local output PNG path (default: screenshots/mm6_<timestamp>.png)")
    return parser.parse_args()


REMOTE_CAPTURE_SCRIPT = r'''
import os
import re
import subprocess
import sys

# 1. Find the running run-game.sh or weston-session process
def find_process():
    cmd = "pgrep -f 'run-game.sh' || pgrep -f 'weston-session.sh' || pgrep -f 'MM6.exe'"
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    pids = [int(p) for p in res.stdout.strip().split() if p.isdigit()]
    return pids

pids = find_process()
if not pids:
    print("ERROR: No active MM6 or Weston session found on console.", file=sys.stderr)
    sys.exit(1)

# Pick run-game.sh PID or first PID
target_pid = pids[0]

# 2. Extract XAUTHORITY and DISPLAY from /proc/<pid>/environ
env_cmd = f"sudo strings /proc/{target_pid}/environ"
res = subprocess.run(env_cmd, shell=True, capture_output=True, text=True)
env_vars = {}
for line in res.stdout.splitlines():
    if "=" in line:
        k, v = line.split("=", 1)
        env_vars[k] = v

display = env_vars.get("DISPLAY", ":0")
xauth = env_vars.get("XAUTHORITY", "")
if not xauth:
    # Search common mm6 runtime paths
    auth_search = subprocess.run("sudo find /run/mm6-r36s-* -name 'xauthority' 2>/dev/null", shell=True, capture_output=True, text=True)
    found = auth_search.stdout.strip().splitlines()
    if found:
        xauth = found[0]

if not xauth:
    print("ERROR: Could not locate XAUTHORITY file.", file=sys.stderr)
    sys.exit(1)

# 3. Find MM6 window ID inside Xwayland
xwininfo_cmd = (
    f"sudo nsenter -t {target_pid} -m /bin/su ark -c "
    f"\"DISPLAY={display} XAUTHORITY={xauth} xwininfo -root -tree\""
)
res = subprocess.run(xwininfo_cmd, shell=True, capture_output=True, text=True)

win_id = None
for line in res.stdout.splitlines():
    # Look for mm6.exe or Wine desktop
    if "Might and Magic" in line or "mm6.exe" in line:
        m = re.search(r'(0x[0-9a-fA-F]+)', line)
        if m:
            win_id = int(m.group(1), 16)
            break

if not win_id:
    for line in res.stdout.splitlines():
        if "Wine desktop" in line or "explorer.exe" in line:
            m = re.search(r'(0x[0-9a-fA-F]+)', line)
            if m:
                win_id = int(m.group(1), 16)
                break

if not win_id:
    # Fallback to root window capture
    win_arg = ""
else:
    win_arg = f"-window_id {win_id}"

remote_out = "/home/ark/mm6_active_capture.png"
subprocess.run(f"rm -f {remote_out}", shell=True)

ffmpeg_cmd = (
    f"sudo nsenter -t {target_pid} -m /bin/su ark -c "
    f"\"DISPLAY={display} XAUTHORITY={xauth} ffmpeg -y -f x11grab {win_arg} "
    f"-video_size 640x480 -i {display} -vframes 1 -update 1 {remote_out}\""
)
cap_res = subprocess.run(ffmpeg_cmd, shell=True, capture_output=True, text=True)
if not os.path.exists(remote_out) or os.path.getsize(remote_out) < 2000:
    print(f"ERROR: Failed to capture frame. Output:\n{cap_res.stderr}", file=sys.stderr)
    sys.exit(1)

# Make readable for scp
subprocess.run(f"chmod 666 {remote_out}", shell=True)
print(f"CAPTURED:{remote_out}:{os.path.getsize(remote_out)}")
'''


def run_ssh_stdin(host, user, script):
    ssh_cmd = [
        "ssh",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        f"{user}@{host}",
        "python3 -"
    ]
    return subprocess.run(ssh_cmd, input=script, capture_output=True, text=True)


def run_ssh(host, user, cmd):
    ssh_cmd = [
        "ssh",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        f"{user}@{host}",
        cmd
    ]
    return subprocess.run(ssh_cmd, capture_output=True, text=True)


def run_scp(host, user, remote_path, local_path):
    scp_cmd = [
        "scp",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        f"{user}@{host}:{remote_path}",
        str(local_path)
    ]
    return subprocess.run(scp_cmd, capture_output=True, text=True)


def main():
    args = parse_args()
    
    if args.output:
        local_path = Path(args.output).resolve()
    else:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        local_dir = Path("screenshots").resolve()
        local_dir.mkdir(parents=True, exist_ok=True)
        local_path = local_dir / f"mm6_{timestamp}.png"
    
    print(f"[SCREENSHOT] Connecting to {args.user}@{args.host}...")
    res = run_ssh_stdin(args.host, args.user, REMOTE_CAPTURE_SCRIPT)
    
    if res.returncode != 0:
        print(f"[SCREENSHOT] Error on remote host:\n{res.stderr or res.stdout}", file=sys.stderr)
        sys.exit(1)
        
    remote_file = None
    for line in res.stdout.splitlines():
        if line.startswith("CAPTURED:"):
            parts = line.split(":")
            remote_file = parts[1]
            size = parts[2]
            print(f"[SCREENSHOT] Remote capture succeeded ({size} bytes). Downloading...")
            break
            
    if not remote_file:
        print(f"[SCREENSHOT] Unexpected response:\n{res.stdout}", file=sys.stderr)
        sys.exit(1)
        
    local_path.parent.mkdir(parents=True, exist_ok=True)
    scp_res = run_scp(args.host, args.user, remote_file, local_path)
    if scp_res.returncode != 0:
        print(f"[SCREENSHOT] SCP failed:\n{scp_res.stderr}", file=sys.stderr)
        sys.exit(1)
        
    # Clean remote file
    run_ssh(args.host, args.user, f"rm -f {remote_file}")
    
    print(f"[SCREENSHOT] Successfully saved screenshot to:\n  {local_path}")


if __name__ == "__main__":
    main()
