#!/usr/bin/env python3
"""
windows_usb.py — Create a UEFI-bootable Windows 11 USB from an ISO.

Two-partition GPT layout:
  Part 1: ~1 GB  FAT32 (ESP) — EFI boot files + sources/boot.wim
  Part 2: rest   NTFS        — Full ISO contents (handles >4 GB install.wim)

Usage:
  sudo python3 windows_usb.py <iso_path> <device>

Example:
  sudo python3 windows_usb.py ~/Win11_25H2_EnglishInternational_x64_v2.iso /dev/sdc
"""

import os
import sys
import subprocess
import tempfile
import shutil
import time
import argparse
from pathlib import Path


def run(cmd, check=True, **kwargs):
    print(f"  $ {' '.join(str(c) for c in cmd)}")
    return subprocess.run(cmd, check=check, **kwargs)


def confirm(prompt):
    while True:
        ans = input(f"\n{prompt}\nType YES to continue, anything else to abort: ").strip()
        if ans == "YES":
            return
        print("Aborted.")
        sys.exit(1)


def part(device, n):
    """Return partition path, handling nvme/mmcblk (p1) vs sdX (1) naming."""
    if "nvme" in device or "mmcblk" in device:
        return f"{device}p{n}"
    return f"{device}{n}"


def unmount_all(device):
    """Unmount all partitions on device."""
    result = subprocess.run(
        ["lsblk", "-o", "MOUNTPOINT", "-n", "-r", device],
        capture_output=True, text=True
    )
    for mp in result.stdout.splitlines():
        mp = mp.strip()
        if mp and mp != "[SWAP]":
            print(f"  Unmounting {mp}")
            subprocess.run(["umount", "-l", mp], check=False)


def partition_disk(device):
    print(f"\n=== Step 1/4: Partitioning {device} ===")
    run(["parted", "-s", device, "mklabel", "gpt"])
    # Partition 1: FAT32, 1 GB, marked ESP
    run(["parted", "-s", device, "mkpart", "EFI", "fat32", "1MiB", "1025MiB"])
    run(["parted", "-s", device, "set", "1", "esp", "on"])
    # Partition 2: NTFS, rest of disk
    run(["parted", "-s", device, "mkpart", "Windows", "ntfs", "1025MiB", "100%"])
    run(["partprobe", device])
    # Wait for kernel to register new partitions
    time.sleep(3)
    run(["lsblk", device])


def format_partitions(device):
    print(f"\n=== Step 2/4: Formatting partitions ===")
    p1, p2 = part(device, 1), part(device, 2)
    run(["mkfs.fat", "-F32", "-n", "EFI", p1])
    run(["mkfs.ntfs", "--fast", "-L", "Windows", p2])


def copy_files(iso_path, device):
    p1, p2 = part(device, 1), part(device, 2)

    with tempfile.TemporaryDirectory(prefix="winusb_") as tmp:
        iso_mnt  = os.path.join(tmp, "iso")
        fat_mnt  = os.path.join(tmp, "fat")
        ntfs_mnt = os.path.join(tmp, "ntfs")
        for d in (iso_mnt, fat_mnt, ntfs_mnt):
            os.makedirs(d)

        print(f"\n=== Step 3/4: Mounting ISO and partitions ===")
        run(["mount", "-o", "ro,loop", iso_path, iso_mnt])
        run(["mount", p1, fat_mnt])
        run(["mount", p2, ntfs_mnt])

        try:
            # --- NTFS: full ISO copy ---
            print(f"\n=== Step 4/4: Copying files ===")
            print("  [NTFS] Copying full ISO contents (this takes several minutes) ...")
            run(["rsync", "-a", "--info=progress2", f"{iso_mnt}/", f"{ntfs_mnt}/"])

            # --- FAT32: boot files only (no large install.wim) ---
            # Use -r (not -a): FAT32 doesn't support Unix ownership/permissions.
            # Skip files starting with . or __ (ISO artifacts, not needed for boot).
            print("  [FAT32] Copying boot files ...")
            for item in sorted(os.listdir(iso_mnt)):
                if item.lower() == "sources":
                    continue  # handled separately below
                if item.startswith(".") or item.startswith("__"):
                    print(f"  [FAT32] Skipping {item} (ISO artifact)")
                    continue
                src = os.path.join(iso_mnt, item)
                run(["rsync", "-r", "--no-owner", "--no-group", src, f"{fat_mnt}/"])

            # Copy sources/boot.wim to FAT32 (bootloader needs it, ~500 MB, under FAT32 limit)
            fat_sources = os.path.join(fat_mnt, "sources")
            os.makedirs(fat_sources, exist_ok=True)
            boot_wim = os.path.join(iso_mnt, "sources", "boot.wim")
            if os.path.exists(boot_wim):
                size_mb = os.path.getsize(boot_wim) // (1024 * 1024)
                print(f"  [FAT32] Copying sources/boot.wim ({size_mb} MB) ...")
                run(["rsync", "-r", "--no-owner", "--no-group",
                     "--info=progress2", boot_wim, f"{fat_sources}/"])
            else:
                print("  WARNING: sources/boot.wim not found in ISO — boot may fail.")

        finally:
            print("\n  Syncing and unmounting ...")
            run(["sync"])
            run(["umount", fat_mnt],  check=False)
            run(["umount", ntfs_mnt], check=False)
            run(["umount", iso_mnt],  check=False)


def show_result(device):
    print("\n=== Result ===")
    run(["lsblk", "-o", "NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT", device])


def main():
    parser = argparse.ArgumentParser(
        description="Create a UEFI-bootable Windows 11 USB from an ISO."
    )
    parser.add_argument("iso",    help="Path to Windows 11 ISO file")
    parser.add_argument("device", help="USB block device (e.g. /dev/sdc)")
    args = parser.parse_args()

    if os.geteuid() != 0:
        sys.exit("Error: run as root — sudo python3 windows_usb.py ...")

    iso    = Path(args.iso).expanduser().resolve()
    device = args.device

    if not iso.exists():
        sys.exit(f"Error: ISO not found: {iso}")
    if not Path(device).exists():
        sys.exit(f"Error: Device not found: {device}")

    iso_gb = iso.stat().st_size / (1024 ** 3)

    print("=" * 60)
    print("  Windows 11 USB Creator")
    print("=" * 60)
    print(f"  ISO:    {iso}  ({iso_gb:.1f} GB)")
    print(f"  Device: {device}")
    print()

    # Show device info
    subprocess.run(["lsblk", "-o", "NAME,SIZE,MODEL,TRAN", device])

    confirm(f"⚠  ALL DATA on {device} will be permanently destroyed.")

    unmount_all(device)
    partition_disk(device)
    format_partitions(device)
    copy_files(str(iso), device)
    show_result(device)

    print("\n✓ Done. Safely remove the USB stick.")
    print("  Boot the target machine from USB — select the Windows 11 entry in Ventoy")
    print("  (or the USB directly if booting without Ventoy).")


if __name__ == "__main__":
    main()
