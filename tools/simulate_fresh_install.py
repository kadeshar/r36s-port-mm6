#!/usr/bin/env python3
"""Simulate fresh installation of Might and Magic VI on R36S console.

This tool safely resets the port to a fresh first-boot state without
affecting game saves or original game assets.
Can run remotely via SSH (ssh/plink) or locally on the console with --local.
"""

import argparse
import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys


REMOTE_SCRIPT = r'''
import os
import sys
import shutil
import glob
import subprocess
from datetime import datetime

def log(msg):
    print(f"[FRESH-INSTALL] {msg}", flush=True)

dry_run = "--dry-run" in sys.argv

# 1. Locate ports dir
candidates = ["/roms2/ports/mm6", "/roms/ports/mm6"]
port_dir = None
for c in candidates:
    if os.path.isdir(c):
        port_dir = c
        break

if not port_dir:
    log("ERROR: Could not find mm6 directory in /roms2/ports or /roms/ports")
    sys.exit(1)

log(f"Target port directory: {port_dir}")
roms_ports = os.path.dirname(port_dir)

# 2. Locate all save files (*.mm6, *.lod, *.sav)
save_extensions = ('.mm6', '.lod', '.sav')
found_saves = []

def scan_saves(directory):
    if not os.path.isdir(directory):
        return []
    result = []
    for root, dirs, files in os.walk(directory):
        for f in files:
            if f.lower().endswith(save_extensions):
                # Avoid data/new.lod as a save file
                if f.lower() in ('new.lod', 'events.lod', 'heroes.lod', 'games.lod', 'icons.lod'):
                    continue
                full_path = os.path.join(root, f)
                rel_path = os.path.relpath(full_path, directory)
                result.append((full_path, rel_path, os.path.getsize(full_path)))
    return result

home_state = os.path.expanduser("~/.local/share/mm6-r36s")
save_locations = [
    ("gamedata_Saves", os.path.join(port_dir, "gamedata", "Saves")),
    ("gamedata_saves", os.path.join(port_dir, "gamedata", "saves")),
    ("home_state_saves", os.path.join(home_state, "saves")),
]

total_saves_count = 0
for loc_name, loc_path in save_locations:
    saves = scan_saves(loc_path)
    total_saves_count += len(saves)
    if saves:
        log(f"Found {len(saves)} save files in {loc_name} ({loc_path})")
        for full, rel, sz in saves:
            found_saves.append((loc_name, full, rel, sz))

log(f"Total save files found: {len(found_saves)}")

# 3. Create backup of all saves
ts = datetime.now().strftime("%Y%m%d_%H%M%S")
backup_dir = os.path.join(roms_ports, f"mm6-saves-backup-{ts}")
log(f"Backing up saves to: {backup_dir}")

if not dry_run:
    os.makedirs(backup_dir, exist_ok=True)
    for loc_name, full, rel, sz in found_saves:
        dest = os.path.join(backup_dir, loc_name, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(full, dest)
    log(f"Backup completed successfully ({len(found_saves)} files saved)")

# 4. Clean runtime logs, stamps and stale session locks (DO NOT touch saves or user game assets)
log_patterns = [
    os.path.join(port_dir, "*.log"),
    os.path.join(port_dir, "*.log.old"),
    os.path.join(port_dir, "*.stamp"),
    os.path.join(port_dir, "log.txt"),
    os.path.join(port_dir, "log.txt.old"),
    os.path.join(port_dir, "logs", "*.log"),
    os.path.join(port_dir, "logs", "*.log.old"),
    os.path.join(port_dir, "logs", "*.stamp"),
    os.path.join(port_dir, "freeze-dumps", "*"),
]

for pattern in log_patterns:
    for item in glob.glob(pattern):
        log(f"Removing runtime artifact: {item}")
        if not dry_run:
            try:
                if os.path.isdir(item):
                    shutil.rmtree(item)
                else:
                    os.remove(item)
            except Exception as e:
                log(f"Notice: could not remove {item}: {e}")

# Clean stale compatibility/wrapper DLLs from gamedata (these are staged dynamically in volatile work)
for compat_name in ('ddraw.dll', 'ddraw.ini', 'dsound.dll', 'dsoal-aldrv.dll', 'openal.ini'):
    compat_path = os.path.join(port_dir, "gamedata", compat_name)
    if os.path.isfile(compat_path):
        log(f"Removing staged compatibility file from gamedata: {compat_path}")
        if not dry_run:
            try:
                os.remove(compat_path)
            except Exception as e:
                log(f"Notice: could not remove {compat_path}: {e}")

# 5. Reset $HOME/.local/share/mm6-r36s runtime artifacts (protecting saves)
if os.path.isdir(home_state):
    log(f"Cleaning runtime artifacts in home state: {home_state}")
    items_to_clean = [
        "session.lock",
        "menu.conf",
        "wineprefix",
        ".initialized",
        ".registry_verified",
        "runtime-verify.stamp",
        "box86-mm6-signal-safe-20261024",
        "pulse-state",
        "pulseaudio-17",
        "pulseaudio-fe591c5f6948"
    ]
    for it in items_to_clean:
        ip = os.path.join(home_state, it)
        if os.path.exists(ip):
            log(f"Cleaning {ip}")
            if not dry_run:
                if os.path.isdir(ip):
                    shutil.rmtree(ip, ignore_errors=True)
                else:
                    try:
                        os.remove(ip)
                    except Exception:
                        pass

# 6. Verification of Game Assets & Saves Integrity
log("=== Post-Reset Integrity Check ===")

# A. Verify saves still exist
post_saves_count = 0
for loc_name, loc_path in save_locations:
    saves = scan_saves(loc_path)
    post_saves_count += len(saves)

log(f"Original saves count: {total_saves_count}, Post-reset saves count: {post_saves_count}")
if post_saves_count < total_saves_count:
    log("ERROR: Saves count decreased! Check backup immediately!")
    sys.exit(1)
else:
    log("PASS: All game saves intact and verified.")

# B. Verify game files still exist
game_exe_found = False
for check_path in [
    os.path.join(port_dir, "gamedata", "MM6.exe"),
    os.path.join(port_dir, "gamedata", "mm6.exe"),
]:
    if os.path.isfile(check_path):
        game_exe_found = True
        log(f"PASS: Game executable verified at {check_path}")
        break

if not game_exe_found:
    log("ERROR: MM6.exe not found in gamedata!")
    sys.exit(1)

# C. Launcher permissions
launcher = os.path.join(roms_ports, "Might and Magic VI.sh")
if os.path.isfile(launcher) and not dry_run:
    os.chmod(launcher, 0o755)
    log("PASS: Might and Magic VI.sh executable permissions set (0755).")

log("=== FRESH INSTALL SIMULATION COMPLETED SUCCESSFULLY ===")
log("Target console is now in clean first-boot state. User can launch game to test fresh initialization.")
'''


def run_remote(host, user, password, dry_run=False):
    print(f"Connecting to {host} as {user}...")

    cmd_prefix = []
    if shutil.which("ssh"):
        cmd_prefix = ["ssh", "-o", "StrictHostKeyChecking=accept-new", f"{user}@{host}"]
    elif shutil.which("plink"):
        cmd_prefix = ["plink", "-batch", "-pw", password, f"{user}@{host}"]
    else:
        print("Error: neither ssh nor plink found in PATH.")
        sys.exit(1)

    args = ["--dry-run"] if dry_run else []
    full_cmd = cmd_prefix + ["python3", "-"] + args
    result = subprocess.run(full_cmd, input=REMOTE_SCRIPT, text=True)
    return result.returncode


def run_local(dry_run=False):
    exec_globals = {"__name__": "__main__"}
    if dry_run:
        sys.argv.append("--dry-run")
    exec(REMOTE_SCRIPT, exec_globals)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Simulate fresh installation of Might and Magic VI on R36S")
    parser.add_argument("--host", default="192.168.50.135", help="Target console IP (default: 192.168.50.135)")
    parser.add_argument("--user", default="ark", help="Console user (default: ark)")
    parser.add_argument("--password", default="ark", help="Console password (default: ark)")
    parser.add_argument("--local", action="store_true", help="Run locally directly on console")
    parser.add_argument("--dry-run", action="store_true", help="Simulate without removing any files")

    args = parser.parse_args()

    if args.local:
        return run_local(dry_run=args.dry_run)
    else:
        return run_remote(args.host, args.user, args.password, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
