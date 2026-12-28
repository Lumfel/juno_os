# Juno OS 1.0 — Debian 13.8 ("Trixie") VirtualBox VM & Snapshot 0 Runbook

> **Input ISO**: `isos/debian-13.8.0-amd64-netinst.iso`
> **Security Guardrail**: Create the root and user passphrases **strictly interactively inside the Debian installer**. Never hardcode or commit passwords anywhere.

---

## 1. Create the VirtualBox VM
1. Open **Oracle VirtualBox** -> **New**.
   - **Name**: `juno-os-debian13-test`
   - **Type**: `Linux` / **Version**: `Debian (64-bit)`
   - **ISO Image**: select `g:\juno_os\isos\debian-13.8.0-amd64-netinst.iso`
   - Check **Skip Unattended Installation** so you control partitioning and passwords interactively.
2. **Hardware**:
   - **Base Memory**: `4096 MB` (matches Intel Celeron Compact baseline; bump to `6144–8192 MB` only if compiling `niri` from source inside the VM)
   - **Processors**: `2–4` CPUs (enable PAE/NX)
   - **EFI**: Check **Enable EFI (special OSes only)** so the VM mirrors bare-metal External Drive 2 UEFI boot
3. **Hard Disk**:
   - Create a new **VDI**, dynamically allocated, **`25 GB`** (or `32 GB` if building `niri` from source inside the VM)
4. **Display / Audio / Network**:
   - **Graphics Controller**: `VMSVGA`, Video Memory **`128 MB`**
   - **3D Acceleration**: **Unchecked** initially for reliable `llvmpipe` Wayland rendering under `niri`
   - **Audio**: Host Audio Driver default, Controller **`Intel HD Audio`**
   - **Network**: **Adapter 1** enabled, attached to **`NAT`**

---

## 2. Clean Debian 13.8 Netinst Install
1. Boot the VM and select **Install** (or **Graphical install**).
2. Configure locale, keyboard (`us`), hostname (`juno-vm`), and domain (leave blank).
3. **Users and Passwords**:
   - Leave root password blank (recommended so your user gets `sudo`), or set a strong root passphrase interactively.
   - Create your normal account (e.g., `juno`) with a passphrase entered **strictly on-device**.
4. **Partitioning**:
   - Choose **Guided - use entire disk** -> **All files in one partition** (ext4 root + EFI).
   - After provisioning, `os-base/scripts/setup-fstab-usb-hdd.sh --apply` can optionally disable disk swap and enforce `noatime` since `zram` handles swap.
5. **Software Selection (`tasksel`)**:
   - **Uncheck** `Debian desktop environment` and all DE sub-items (`GNOME`, `KDE`, etc.).
   - **Keep checked**: `standard system utilities` (and optionally `SSH server` if you prefer SSHing in from Windows).
6. Complete installation, unmount the ISO, and reboot to the clean TTY login prompt.

---

## 3. Take Snapshot 0
1. Shut down the clean VM cleanly (`sudo poweroff`).
2. In VirtualBox -> **Snapshots** -> **Take** -> name it **`Snapshot 0 - Clean Debian 13.8 Base`**.
3. If any experiment breaks during Phase 1–4, restore **Snapshot 0** immediately.

---

## 4. Exact Post-Snapshot 0 Commands (Inside the Debian VM)
Log in at the TTY with the user account you created on-device, then run:

### Option A — Clone the repository over Git
```bash
sudo apt-get update && sudo apt-get install -y git ca-certificates
git clone <YOUR_JUNO_OS_REPO_URL> ~/juno_os
cd ~/juno_os
git checkout phase-1-debian-niri-base
```

### Option B — Copy from a VirtualBox Shared Folder
Attach `g:\juno_os` as a read-only shared folder named `juno_os` (or use `scp` if SSH server is enabled), then copy into `~/juno_os` so `os-base/` scripts have native Unix permissions and LF line endings.

### Dry-Run First (Zero System Changes)
```bash
bash -n os-base/scripts/*.sh os-base/ufw/*.sh
bash os-base/scripts/detect-hardware-profile.sh --dry-run
bash os-base/scripts/provision-base.sh --dry-run
```

### Optional Static Lint (if you install `shellcheck` inside Debian)
```bash
sudo apt-get install -y shellcheck
shellcheck os-base/scripts/*.sh os-base/ufw/*.sh
```

### Live Phase 1 Provisioning
```bash
# Add --apply-fstab to also enforce ext4 noatime and disable disk-backed swap in /etc/fstab
# Add --allow-ssh if you enabled SSH server during Netinst
sudo bash os-base/scripts/provision-base.sh
```

### Reboot & Launch `niri` Wayland Session
```bash
sudo reboot
# After logging in on TTY1:
niri-session
```

### Verify Phase 1 (Run inside `niri` via `Mod+Return`, or from TTY)
```bash
bash ~/juno_os/os-base/scripts/verify-phase1.sh
```

### Verify Zen Browser on Native Wayland
- Press `Mod+B` (or run `juno-browser &`).
- Open `about:support` in Zen Browser and confirm **Window Protocol** reports **`wayland`**.
- Verify `Super_L` triggers the Phase 1 `juno-shell` stub cleanly without crashing `niri`.
- Once verified, report results so the VirtualBox boot-test checkboxes in `phase.md` can be checked off and Phase 2 can unlock.
