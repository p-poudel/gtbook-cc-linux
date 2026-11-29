# Infinix GT Book Control Center for Linux — Documentation

A unified, native **GTK4 + Libadwaita** Control Center, background daemon (`gtbook-ccd`), system tray indicator, CLI (`gtbook-cc`), encrypted diagnostics logger, and modular plugin/HAL system for **Infinix GT Book (GL613 / BYD N16)** laptops running Linux.

---

## 1. Integrated Features (Unified from All 5 Reference Projects)

| Subsystem | Hardware Interface | Integrated Capabilities |
| :--- | :--- | :--- |
| **Performance & Power Modes** | ACPI WMBA (`\_SB_.AMW0.WMBA`, `BYDL`, EC `0x40`) + `powerprofilesctl` | Quiet / Balanced / Gaming switching synced with `power-profiles-daemon` |
| **Smart Cooling & Fan Curves** | EC `0x41` (override), `0x4C` (CPU PWM `35..144`), `0x4D` (GPU PWM `45..183`), `0x08`/`0x09` (RPM) | Progressive curves (Quiet, Balanced, Aggressive), dedicated Max Fan Boost toggle (`toggle_max_fan`), 5-point Cairo curve editor, 3 °C anti-hunting hysteresis, cold-boot `0x41=0` safety |
| **4-Zone Keyboard RGB & Motions** | BYD USB HID (`340E:8002`, Interface 1, EP `0x02`) + `/dev/hidraw*` | Hardware effects (Static, Breath, Gradual, Rainbow, Flow, Wave), per-zone 4-zone packets (`0x60..0x77`), 4 custom software motions (`MagneticSlingshot`, `ChromaticRelay`, `TimeFracture`, `OrbitalEclipse`), 6 curated designer presets |
| **Rear Mecha Bar** | EC `0x5E` bitmask (`0x02`) + `/dev/ttyS4` (`SerialIoUart1`, 115200 baud, 17-byte frames) | Always On, Breath, Rhythm, Jump, Round, Cover, Slice, Balance, Game modes + suspend/resume auto-restore via `logind` D-Bus |
| **GPU MUX & USB Sleep Charging** | EC `0xC0` (`1=dGPU`, `2=Hybrid`, `3=iGPU`) + EC `0x4E` (`2=On`, `0=Off`) + SMI `3` | MUX switching, USB port power while suspended |
| **Display & Battery Intelligence** | `/sys/class/power_supply/BAT*`, Mutter D-Bus / `kscreen-doctor` / `hyprctl` / `wlr-randr` / `xrandr`, `brightnessctl` | 60 Hz / 120 Hz switching, automatic AC/Battery refresh rate, 80% longevity alert, wattage/voltage/wear/cycle metrics, Super/Win key lock (`uinput` + compositor) |
| **Editable Game Automation** | `/proc/*/comm` + `/proc/*/cmdline` | Add, edit, enable/disable, or delete game profiles (native Linux & Proton `.exe`), pick running processes, snapshot & restore state on exit |
| **3 Extra Hardware Keys** | Linux `evdev` (`/dev/input/event*`) + `99-gtbook-keys.hwdb` + EC `0x40` polling | Supports `F15–F23`, `KEY_PROG1..3`, raw unmapped `MSC_SCAN` scancodes, live **Capture Key** wizard in UI, and EC `0x40` hardware mode sync |
| **Security & Encrypted Logging** | `gtbook` group + udev (`0660`/`0640`) + AES-256-GCM | Non-root GUI & daemon, EC address allowlist, AES-256-GCM rotating logs (`~/.local/share/gtbook-cc/logs/diagnostics.enc.log`) |

---

## 2. System Dependencies

### Arch Linux / EndeavourOS / CachyOS
```bash
sudo pacman -S python python-gobject gtk4 libadwaita libayatana-appindicator \
  python-pyserial python-pyusb python-psutil python-cryptography \
  acpi_call-dkms brightnessctl power-profiles-daemon
```

### Ubuntu / Debian / Pop!_OS
```bash
sudo apt update
sudo apt install python3 python3-pip python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 \
  gir1.2-ayatanaappindicator3-0.1 python3-serial python3-usb python3-psutil \
  python3-cryptography acpi-call-dkms brightnessctl power-profiles-daemon
```

### Fedora
```bash
sudo dnf install python3 python3-gobject gtk4 libadwaita libayatana-appindicator-gtk3 \
  python3-pyserial python3-pyusb python3-psutil python3-cryptography \
  brightnessctl
# Fedora 41+ uses tuned-ppd (which provides ppd-service / powerprofilesctl) by default.
# Note: install acpi_call kernel module via COPR or build from source if Secure Boot is disabled.
```

---

## 3. Installation

1. Clone or extract the `linux_app` directory and make the scripts executable:
   ```bash
   chmod +x scripts/install.sh scripts/uninstall.sh
   ```
2. Run the installer as root (it detects your `$SUDO_USER` automatically):
   ```bash
   sudo ./scripts/install.sh
   ```
3. **Log out and log back in** (or reboot) so your user session acquires the new `gtbook` and `dialout` group memberships.
4. Verify hardware permissions and interfaces:
   ```bash
   gtbook-cc doctor
   ```
5. Launch the native GTK4/Libadwaita Control Center:
   ```bash
   gtbook-cc-gui
   ```

### What `install.sh` Configures
- Creates the dedicated system group **`gtbook`** and adds your user to `gtbook`, `dialout`, and `input` (for non-root hardware key listening).
- Installs `/etc/udev/rules.d/99-gtbook-cc.rules` with `0660`/`0640` permissions (never world-writable `0666`) for USB `340e:8002`, `hidraw`, `ttyS4` / `CH340`, backlight sysfs, and keyboard/WMI `event*` nodes.
- Installs `/etc/udev/hwdb.d/99-gtbook-keys.hwdb` and updates `systemd-hwdb` so common Infinix GT Book AT scancodes map cleanly to `KEY_PROG1..3`.
- Configures `/etc/modules-load.d/gtbook-cc.conf` to load `acpi_call` (and optionally `ec_sys` if compiled into your kernel — **not required** for fans, modes, refresh rate, or Super-key lock).
- Installs and enables `/etc/systemd/system/gtbook-cc-ec-perms.service` to apply `chgrp gtbook` + `0660`/`0640` on `/proc/acpi/call` and `/sys/kernel/debug/ec/ec0/io`.
- Installs user background service `gtbook-ccd.service` and tray autostart entry.

---

## 4. Security & Encrypted Diagnostics

- **Zero-Root GUI**: Neither `gtbook-cc-gui` nor `gtbook-ccd` runs as `root`. Hardware access is mediated strictly through the `gtbook` group and EC RAM address allowlisting (`gtbook_cc/security/permissions.py`).
- **Encrypted Local Logs**: Diagnostic events are encrypted with **AES-256-GCM** (`cryptography`) using a `0600` per-installation key derived via PBKDF2-HMAC-SHA256 bound to `/etc/machine-id`.
  - View decrypted logs in the GUI under **Diagnostics & Logs → Decrypt & Refresh**, or via CLI:
    ```bash
    gtbook-cc logs --decrypt --limit 100
    ```

---

## 5. Modular Architecture & Plugin Integration

### Hardware Abstraction Layer (`gtbook_cc/hal/`)
Future Linux kernel platform drivers (e.g. a future `infinix-wmi` hwmon/platform driver) can be added by subclassing `ThermalDriver`, `LightingDriver`, `TelemetryDriver`, or `MuxPowerDriver` in `gtbook_cc/hal/base.py` and registering them with `DriverRegistry.register_*(driver, priority=True)`.

### Drop-In User Plugins (`~/.config/gtbook-cc/plugins/*.py`)
Place any `.py` file containing a subclass of `GTBookPlugin` in `~/.config/gtbook-cc/plugins/`:
```python
from gtbook_cc.plugins.base import GTBookPlugin, PluginContext, PluginMetadata

class CustomThermalAlert(GTBookPlugin):
    metadata = PluginMetadata(
        plugin_id="user.thermal_alert",
        name="High Temp Alert",
        version="1.0.0",
        author="You",
        description="Notifies if CPU exceeds 90 C.",
    )

    def on_telemetry(self, ctx: PluginContext, snapshot: dict) -> None:
        if snapshot.get("cpu_temp", 0) >= 90:
            ctx.notify("Thermal Warning", "CPU reached 90 C")
```

---

## 6. Uninstallation

Run the uninstaller to stop the daemon/tray, disable systemd units, remove udev/Polkit/desktop files, uninstall the Python package, and remove the `gtbook` group:
```bash
sudo ./scripts/uninstall.sh
```
To also purge user configuration and encrypted logs:
```bash
rm -rf ~/.config/gtbook-cc ~/.local/share/gtbook-cc ~/.local/state/gtbook-cc
```

---

## 7. Troubleshooting

1. **`/proc/acpi/call` missing or permission denied**
   - Ensure Secure Boot is disabled (unsigned DKMS modules like `acpi_call` cannot load under Secure Boot unless MOK-signed).
   - Run `sudo modprobe acpi_call && sudo systemctl restart gtbook-cc-ec-perms.service`.
   - Confirm `groups` output includes `gtbook`. If not, log out and back in.
2. **Rear Mecha Bar not responding**
   - Check `ls -l /dev/ttyS4` — it should belong to group `gtbook` or `dialout` with `crw-rw----`.
   - Verify firmware node UID detection: `cat /sys/class/tty/ttyS*/device/firmware_node/uid`.
3. **System Tray Icon not visible on GNOME**
   - GNOME requires the **AppIndicator and KStatusNotifierItem Support** extension (`gnome-shell-extension-appindicator`).
4. **Refresh rate toggle or Super/Windows key lock does not work (`ec_sys` is NOT required)**
   - Neither **Panel Refresh Rate** nor **Lock Super / Windows Key** uses `ec_sys` or `acpi_call` — `ec_sys` is completely optional and only used for passive debug EC RAM reads.
   - **Panel Refresh Rate**: works natively on **GNOME Wayland** via `org.gnome.Mutter.DisplayConfig` D-Bus (`Gio`), **KDE Plasma** via `kscreen-doctor`, **Hyprland** via `hyprctl`, **wlroots** via `wlr-randr`, and **X11** via `xrandr`. Make sure `gtbook-ccd` was restarted (`systemctl --user restart gtbook-ccd`) after installing so it inherits `WAYLAND_DISPLAY` / `DBUS_SESSION_BUS_ADDRESS`.
   - **Lock Super / Windows Key**: uses kernel-level `/dev/uinput` + `EVIOCGRAB` key interception in `gtbook-ccd` (works everywhere including Wayland and Proton games), plus GNOME `org.gnome.mutter overlay-key` and KDE `kwinrc` `ModifierOnlyShortcuts`. Run `gtbook-cc doctor` and check `uinput_grab_active: true`.
5. **Extra 3 laptop hardware keys do not respond OR lock the session / turn off the display**
   - On some Infinix GT Book units, extra hardware keys emit `KEY_COFFEE` (`XF86ScreenSaver`), `KEY_SLEEP`, `KEY_DISPLAY_OFF`, or a rapid `Super+L` macro on Linux.
   - Make sure your user belongs to `gtbook` and `input` (`groups` command — re-run `sudo ./scripts/install.sh` and log out/in so `/dev/uinput` and `/dev/input/event*` permissions take effect).
   - Keep **Extra Keys → Prevent OS Session Lock & Display Off** enabled: `gtbook-ccd` grabs input events via `EVIOCGRAB`, forwards normal typing through `/dev/uinput`, and swallows captured extra/lock keys before GNOME, KDE, or `systemd-logind` sees them. It also clears GNOME `screensaver-static` (`XF86ScreenSaver`) while running.
   - If a captured key emits `KEY_COFFEE` / `ScreenLock` or `Super+L`, click **Remap hwdb** next to that slot in **Extra Keys** to permanently remap its raw scancode to `prog1`/`prog2`/`prog3` in `/etc/udev/hwdb.d/99-gtbook-keys-custom.hwdb`.
   - Inspect live events from terminal:
     ```bash
     gtbook-cc keys --listen --timeout 15
     ```
6. **App opens in Simulation Mode**
   - This is intentional when running on non-GTBook hardware or when `acpi_call` is unavailable. Run `gtbook-cc doctor` to see which kernel interface is missing.
