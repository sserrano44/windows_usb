# windows_usb

Create a UEFI-bootable Windows 11 USB stick from an ISO on Linux — no Ventoy, no WoeUSB required.

## Why

Most Linux tools fail to create a bootable Windows USB because `sources/install.wim` is often larger than 4 GB, which exceeds the FAT32 file size limit. UEFI firmware can only boot from FAT32, creating a conflict.

This script resolves it with a two-partition GPT layout:

| Partition | Size | Filesystem | Contents |
|-----------|------|------------|----------|
| 1 (ESP)   | 1 GB | FAT32      | EFI boot files + `sources/boot.wim` |
| 2         | rest | NTFS       | Full ISO contents (including large `install.wim`) |

UEFI boots from the FAT32 ESP, loads the Windows PE installer from `boot.wim`, and the installer finds `install.wim` on the NTFS partition.

## Requirements

- Linux with `parted`, `dosfstools`, `ntfs-3g`, `rsync` installed
- Ubuntu/Debian: `sudo apt install parted dosfstools ntfs-3g rsync`
- Python 3.6+
- A USB stick ≥ 8 GB
- A Windows 11 ISO (e.g. obtained via [Mido](https://github.com/ElliotKillick/Mido))

## Usage

```bash
sudo python3 windows_usb.py <path/to/Win11.iso> <device>
```

Example:

```bash
sudo python3 windows_usb.py ~/Win11_25H2_English_x64.iso /dev/sdc
```

The script will:

1. Show the target device info and ask for `YES` confirmation before touching the disk
2. Wipe the USB and create a GPT partition table
3. Format partition 1 as FAT32 (ESP) and partition 2 as NTFS
4. Copy the full ISO to the NTFS partition (~7–10 min depending on USB speed)
5. Copy boot files + `sources/boot.wim` to the FAT32 partition
6. Sync and unmount cleanly

## Finding the right device

```bash
lsblk -o NAME,SIZE,MODEL,TRAN | grep -v loop
```

Look for your USB stick by model name and `usb` transport. **Never guess** — passing the wrong device will destroy data.

## Notes

- Tested on Ubuntu 24.04 with a Windows 11 25H2 ISO
- Target machine must be UEFI (not legacy BIOS) — the GPT/ESP layout will not boot in CSM/legacy mode
- Does not support Secure Boot bypass — if the target machine requires it, disable Secure Boot in UEFI settings before installing
