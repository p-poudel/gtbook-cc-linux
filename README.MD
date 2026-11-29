# Infinix GT Book Control Center for Linux (`gtbook-cc`)

A unified, native **GTK4 + Libadwaita** Control Center, background daemon (`gtbook-ccd`), system tray indicator, CLI (`gtbook-cc`), AES-256-GCM encrypted diagnostics logger, and modular HAL/plugin platform for **Infinix GT Book (GL613 / BYD N16)** laptops running Linux.

---

## Features

- **Performance Modes & PPD Sync** — Switches **Quiet / Balanced / Gaming** via ACPI WMBA (`\_SB_.AMW0.WMBA`, `BYDL`, EC `0x40`) and keeps `power-profiles-daemon` (`powerprofilesctl`) synchronized.
- **Smart Cooling & Custom Fan Curves** — Interactive 5-point Cairo fan-curve editor with **OEM Auto**, **Quiet**, **Balanced**, **Aggressive**, **Manual**, and **Max Fan Boost** toggle, 3 °C anti-hunting hysteresis, cold-boot `0x41=0` safety handshake, and safe BYD N16 EC PWM ceilings (`0x4C` CPU `35..144`, `0x4D` GPU `45..183`).
- **4-Zone Keyboard RGB & Custom Motions** — Direct BYD USB HID (`340E:8002`, Interface 1, EP `0x02`) / `/dev/hidraw*` control supporting built-in effects, per-zone 4-zone color control, 6 curated presets, and 4 software motion engines (`MagneticSlingshot`, `ChromaticRelay`, `TimeFracture`, `OrbitalEclipse`).
- **Rear Mecha Bar Control** — Manages EC `0x5E` power bitmask + `/dev/ttyS4` (`SerialIoUart1`, `115200` baud, 17-byte frames) with Always On, Breath, Rhythm, Jump, Round, Cover, Slice, Balance, and Game modes, plus automatic suspend/resume restoration via `systemd-logind`.
- **GPU MUX & USB Sleep Charging** — Switches **dGPU / Hybrid / iGPU** (`EC 0xC0`) and toggles USB sleep charging (`EC 0x4E` + SMI `3`).
- **Display Refresh Rate & Gaming Input Guard** — One-click **60 Hz / 120 Hz** switching with live panel-rate syncing across **GNOME Wayland** (`org.gnome.Mutter.DisplayConfig` D-Bus), **KDE Plasma** (`kscreen-doctor`), **Hyprland** (`hyprctl`), **wlroots** (`wlr-randr`), and **X11** (`xrandr`), panel brightness slider (`brightnessctl`), battery health/wear/wattage intelligence, and **Lock Super / Windows Key** (`uinput` grab + GNOME Mutter / KDE KWin / X11).
- **Editable Game Automation** — Add, edit, enable/disable, or delete per-game profiles (native Linux binaries and Proton `.exe` processes), pick from live running processes, and automatically restore previous power/fan/display/Super-lock settings when a game exits.
- **3 Extra Hardware Keys (`evdev` + `uinput` + `hwdb`)** — Supports `F15–F23`, `KEY_PROG1..3`, raw unmapped `MSC_SCAN` scancodes, EC `0x40` hardware mode sync, a live **Capture Key** wizard, kernel-level key swallowing (`EVIOCGRAB` + `/dev/uinput`) so lock/display-off hardware keys never lock your desktop session, and optional Polkit `systemd-hwdb` scancode remapping.
- **Zero-Root Least-Privilege Security** — Uses a dedicated `gtbook` system group with `0660`/`0640` udev rules (never `0666`), EC register write allowlisting, and **AES-256-GCM** encrypted rotating logs (`~/.local/share/gtbook-cc/logs/diagnostics.enc.log`).
- **Modular HAL & Drop-In Plugins** — Clean Hardware Abstraction Layer (`gtbook_cc/hal/`) plus hot-discoverable user plugins in `~/.config/gtbook-cc/plugins/*.py`.

---

## Hardware Interface Matrix

| Subsystem | Kernel / Bus Interface | Notes |
| :--- | :--- | :--- |
| **Performance / Thermal / MUX** | `/proc/acpi/call` (`acpi_call`), `/sys/kernel/debug/ec/ec0/io` (optional `ec_sys`) | `ec_sys` is optional and only used for passive debug EC RAM reads |
| **4-Zone Keyboard RGB** | USB `340e:8002` (`pyusb` / `/dev/hidraw*`) | 64-byte `0x06` packets with byte-63 checksum |
| **Rear Mecha Bar** | `/dev/ttyS4` (`SerialIoUart1`) + EC `0x5E` | 17-byte `0x34 0x0E` UART frames at `115200` baud |
| **Battery & Backlight** | `/sys/class/power_supply/BAT*`, `/sys/class/backlight/*`, `brightnessctl` | Standard Linux sysfs |
| **Display Refresh Rate** | Mutter D-Bus, `kscreen-doctor`, `hyprctl`, `wlr-randr`, `xrandr` | No `ec_sys` or `acpi_call` required |
| **Extra Keys & Win Lock** | `/dev/input/event*` (`EVIOCGRAB`), `/dev/uinput`, `99-gtbook-keys.hwdb` | Non-root access via `gtbook` + `input` groups |

---

## Repository Structure

```text
.
├── linux_app/                      # Native Linux Python application & packaging
│   ├── gtbook_cc/
│   │   ├── cli.py                  # Unified CLI (`gtbook-cc`)
│   │   ├── config.py               # Persistent JSON config (~/.config/gtbook-cc/)
│   │   ├── daemon/                 # Background service (`gtbook-ccd`), IPC, AppIndicator tray
│   │   ├── engines/                # Fan curve governor, lighting effects, game automation, telemetry
│   │   ├── hal/                    # ACPI WMBA, USB HID, Mecha UART, evdev/uinput hotkeys, desktop HAL
│   │   ├── plugins/                # Plugin base class, discovery manager & built-in plugins
│   │   ├── security/               # Group/EC/path permission checks & AES-256-GCM logger
│   │   └── ui/                     # GTK4 + Libadwaita responsive UI & Cairo fan-curve widget
│   ├── packaging/                  # udev rules, hwdb keymap, systemd user unit, Polkit helper
│   ├── scripts/                    # `install.sh` and `uninstall.sh`
│   ├── tests/                      # Python unit test suite (`test_gtbook_cc.py`)
│   └── DOCUMENTATION.md            # Detailed installation & troubleshooting guide
├── src/                            # Optional web companion & Linux package exporter UI
└── server.ts                       # Express + Vite server serving `.tar.gz` bundle download
```

---

## Dependencies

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
# Fedora 41+ ships tuned-ppd (providing ppd-service / powerprofilesctl) by default;
# only install power-profiles-daemon if no ppd-service provider is installed.
# Install acpi_call via COPR or from source (Secure Boot must be disabled or module MOK-signed).
```

> **Note on `ec_sys`:** You do **not** need `ec_sys` for fan control, performance modes, GPU MUX, display refresh rate switching, or Super-key locking. `acpi_call` handles all active hardware control; `ec_sys` is strictly optional for passive sysfs EC RAM inspection.

---

## Installation

1. Enter `linux_app` and make the install/uninstall scripts executable:
   ```bash
   cd linux_app
   chmod +x scripts/install.sh scripts/uninstall.sh
   ```
2. Run the installer with `sudo` (it automatically detects `$SUDO_USER`):
   ```bash
   sudo ./scripts/install.sh
   ```
3. **Log out and log back in** (or reboot) so your user session picks up the new `gtbook`, `dialout`, and `input` group memberships.
4. Verify permissions and restart the user daemon:
   ```bash
   systemctl --user restart gtbook-ccd
   gtbook-cc doctor
   ```
5. Launch the native Control Center UI:
   ```bash
   gtbook-cc-gui
   ```

### What `install.sh` Configures
- Creates the `gtbook` system group and adds your user to `gtbook`, `dialout`, and `input`.
- Installs `/etc/udev/rules.d/99-gtbook-cc.rules` (`0660`/`0640` permissions for USB `340e:8002`, `hidraw`, `ttyS4`, backlight sysfs, `/dev/uinput`, and keyboard `event*` nodes).
- Installs `/etc/udev/hwdb.d/99-gtbook-keys.hwdb` and updates `systemd-hwdb`.
- Installs `/usr/local/bin/gtbook-cc-repair` + Polkit policy for one-click scancode remapping from the UI.
- Installs and enables `gtbook-cc-ec-perms.service`, user service `gtbook-ccd.service`, desktop launcher, and tray autostart entry.

---

## CLI Usage

```bash
gtbook-cc doctor                          # Check group membership & kernel/hardware interfaces
gtbook-cc status                          # Print live telemetry, daemon state, and active refresh rate
gtbook-cc mode <quiet|balanced|gaming>    # Switch performance mode
gtbook-cc fan <oem_auto|quiet|balanced|aggressive|max|off>
gtbook-cc gpu <dgpu|hybrid|igpu>          # Switch GPU MUX mode
gtbook-cc mecha <on|off|toggle|cycle> --mode always_on --rgb 0 220 255 --brightness 80
gtbook-cc rgb <R> <G> <B> --brightness 255 --mode always
gtbook-cc keys --listen --timeout 15      # Inspect live evdev keycodes & raw scancodes
gtbook-cc logs --decrypt --limit 100      # Decrypt & inspect AES-256-GCM diagnostic logs
```

---

## Keyboard Shortcuts (GUI)

- `Ctrl+1` … `Ctrl+8` — Switch sidebar sections
- `Ctrl+D` — Toggle dark / light theme
- `F1` — Jump to Diagnostics & Logs

---

## Plugin Development

Drop any `.py` file subclassing `GTBookPlugin` into `~/.config/gtbook-cc/plugins/`:

```python
from gtbook_cc.plugins.base import GTBookPlugin, PluginContext, PluginMetadata


class CustomThermalAlert(GTBookPlugin):
    metadata = PluginMetadata(
        plugin_id="user.thermal_alert",
        name="High Temp Alert",
        version="1.0.0",
        author="Your Name",
        description="Warns when CPU reaches 90 C.",
    )

    def on_telemetry(self, ctx: PluginContext, snapshot: dict) -> None:
        if snapshot.get("cpu_temp", 0) >= 90:
            ctx.notify("Thermal Warning", "CPU reached 90 C")
```

To add support for future Linux kernel drivers (such as a mainline `infinix-wmi` hwmon driver), subclass `ThermalDriver`, `LightingDriver`, `TelemetryDriver`, or `MuxPowerDriver` in `gtbook_cc/hal/base.py` and register it via `DriverRegistry`.

---

## Running Tests & Web Companion

### Python Backend & HAL Tests
```bash
python3 -m compileall -q linux_app/gtbook_cc
python3 linux_app/tests/test_gtbook_cc.py
```

### Optional Web Companion & Archive Downloader
```bash
npm install
npm run dev
```

---

## Uninstallation

```bash
cd linux_app
sudo ./scripts/uninstall.sh
```

To also remove saved configuration and encrypted logs:
```bash
rm -rf ~/.config/gtbook-cc ~/.local/share/gtbook-cc ~/.local/state/gtbook-cc
```

---

## Troubleshooting

See [`linux_app/DOCUMENTATION.md`](linux_app/DOCUMENTATION.md) for detailed troubleshooting steps covering Secure Boot / `acpi_call`, `ttyS4` Mecha Bar detection, GNOME AppIndicator tray icons, Wayland refresh rate / Super-key lock verification, and hardware key remapping.

---

## Acknowledgements

Hardware protocols and register mappings in `gtbook-cc` were unified from community reverse-engineering work across:
- [LoggingNewMemory/Infinix-GTBook](https://github.com/LoggingNewMemory/Infinix-GTBook)
- [sanidhyy/infinix-gtbook-mecha-bar](https://github.com/sanidhyy/infinix-gtbook-mecha-bar)
- [gaurishmehra/infinix-gt-book-reverse-engineered](https://github.com/gaurishmehra/infinix-gt-book-reverse-engineered)
- [yashwantmandal26/Infinix-GT-Book-Custom-Control-Center](https://github.com/yashwantmandal26/Infinix-GT-Book-Custom-Control-Center)
- [Tejeshwar2006/infinix-gtbook-control-centre-linux-version](https://github.com/Tejeshwar2006/infinix-gtbook-control-centre-linux-version)
