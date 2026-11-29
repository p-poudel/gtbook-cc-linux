export interface RepoSynthesisRow {
  repository: string;
  author: string;
  keyContribution: string;
  integratedModule: string;
}

export const REPO_SYNTHESIS: RepoSynthesisRow[] = [
  {
    repository: 'LoggingNewMemory/Infinix-GTBook',
    author: 'LoggingNewMemory',
    keyContribution:
      'BYD USB HID 64-byte protocol (340E:8002), 4-zone commands (0x60–0x77), RxField telemetry offsets, SMI/MemIO WMBA calls',
    integratedModule: 'gtbook_cc/hal/usb_hid.py · gtbook_cc/hal/wmba.py',
  },
  {
    repository: 'sanidhyy/infinix-gtbook-mecha-bar',
    author: 'sanidhyy',
    keyContribution:
      'Rear Mecha Bar 17-byte UART protocol (/dev/ttyS4, 115200 baud, 0x34 0x0E), mode cycle, suspend/resume state persistence',
    integratedModule: 'gtbook_cc/hal/mecha_serial.py · gtbook_cc/daemon/service.py',
  },
  {
    repository: 'gaurishmehra/infinix-gt-book-reverse-engineered',
    author: 'gaurishmehra',
    keyContribution:
      'Complete EC RAM map (0x40–0xC0), WMBA payload layout, SerialIoUart1 ACPI UID detection, AC/Battery brightness switching',
    integratedModule: 'gtbook_cc/hal/capabilities.py · gtbook_cc/hal/wmba.py',
  },
  {
    repository: 'yashwantmandal26/Infinix-GT-Book-Custom-Control-Center',
    author: 'yashwantmandal26',
    keyContribution:
      '5-point fan curve with 3°C hysteresis, cold-boot 0x41=0 safety, 4 custom motions, 6 designer presets, Audio EQ 2.0, Game Automation',
    integratedModule: 'gtbook_cc/engines/fan_curve.py · gtbook_cc/engines/lighting.py · gtbook_cc/engines/game_automation.py',
  },
  {
    repository: 'Tejeshwar2006/infinix-gtbook-control-centre-linux-version',
    author: 'Tejeshwar2006',
    keyContribution:
      'ec_sys debugfs telemetry map (0x56–0xEC), powerprofilesctl, supergfxctl, brightnessctl, HID diagnostic probing, simulation fallback',
    integratedModule: 'gtbook_cc/hal/ec_sysfs.py · gtbook_cc/hal/linux_platform.py · gtbook_cc/hal/registry.py',
  },
];

export interface EcRegisterSpec {
  address: string;
  name: string;
  access: string;
  description: string;
}

export const EC_REGISTER_MAP: EcRegisterSpec[] = [
  { address: '0x08 / 0x09', name: 'FAN_RPM', access: 'RO', description: 'CPU and GPU fan tachometers (value × 100 RPM)' },
  { address: '0x40', name: 'SYSTEM_MODE', access: 'RW', description: '0 = Quiet/Office, 1 = Balanced/Performance, 2 = Gaming' },
  { address: '0x41', name: 'FAN_OVERRIDE', access: 'RW', description: '0 = OEM Auto Curve (cold-boot safe), 1 = Manual/Full PWM' },
  { address: '0x4C / 0x4D', name: 'FAN_PWM_DUTY', access: 'RW', description: 'Manual CPU (0x4C) and GPU (0x4D) fan duty 0–255' },
  { address: '0x4E', name: 'USB_SLEEP_CHG', access: 'RW', description: '2 = USB ports powered while suspended, 0 = Off (+ SMI 3)' },
  { address: '0x56 / 0x58', name: 'CPU_GPU_TEMP', access: 'RO', description: 'ec_sys debugfs live CPU (0x56) and GPU (0x58) °C' },
  { address: '0x5E', name: 'LIGHT_MASK', access: 'RW', description: 'Bit 0 = Keyboard, Bit 1 = Backstrip Off, Bit 7 = Light Page' },
  { address: '0xC0', name: 'GPU_MUX_MODE', access: 'RW', description: '1 = dGPU Only, 2 = Hybrid Dynamic, 3 = iGPU Only' },
];

export interface LightingPreset {
  name: string;
  description: string;
  zones: [string, string, string, string];
  mechaColor: string;
  mechaMode: string;
}

export const DESIGNER_PRESETS: LightingPreset[] = [
  {
    name: 'Cyberpunk 2077',
    description: 'Neon Cyan & Hot Magenta with Electric Gold accents',
    zones: ['#00F0FF', '#FF0080', '#FFD700', '#8A2BE2'],
    mechaColor: '#00F0FF',
    mechaMode: 'always_on',
  },
  {
    name: 'Esports Crimson',
    description: 'Predator red with intense crimson WASD and ember accents',
    zones: ['#FF1414', '#DC0028', '#FF5000', '#A00014'],
    mechaColor: '#FF1414',
    mechaMode: 'always_on',
  },
  {
    name: 'Ocean Abyss',
    description: 'Deep oceanic blues, marine turquoise, and seafoam',
    zones: ['#0096FF', '#00D2FF', '#00FFB4', '#0064C8'],
    mechaColor: '#00D2FF',
    mechaMode: 'breath',
  },
  {
    name: 'Synthwave 80s',
    description: 'Retro sunset orange, neon pink, ultraviolet, and cyan',
    zones: ['#FF5A00', '#FF006E', '#8200FF', '#00DCFF'],
    mechaColor: '#FF006E',
    mechaMode: 'cover',
  },
  {
    name: 'Nordic Aurora',
    description: 'Emerald green, glacial teal, polar blue, and violet',
    zones: ['#22C55E', '#06B6D4', '#3B82F6', '#A855F7'],
    mechaColor: '#22C55E',
    mechaMode: 'breath',
  },
  {
    name: 'Matrix Digital',
    description: 'Phosphor green, cyber lime, and dark emerald',
    zones: ['#00FF46', '#1EDC32', '#00B428', '#50FF64'],
    mechaColor: '#00FF46',
    mechaMode: 'game',
  },
];

export interface EncryptedLogSample {
  ts: string;
  level: 'INFO' | 'WARN' | 'ERROR';
  component: string;
  event: string;
  details: string;
  ciphertext: string;
}

export const SAMPLE_LOGS: EncryptedLogSample[] = [
  {
    ts: '19:40:02',
    level: 'INFO',
    component: 'daemon',
    event: 'started',
    details: '{"cipher":"AES-256-GCM","group":"gtbook","cold_boot_0x41":0}',
    ciphertext: 'GTL1:9fA2cQ8xR4mL0pZ7vB1nK5wT3yH6jD2sP8eU4aM1cV9xQ0rL',
  },
  {
    ts: '19:40:05',
    level: 'INFO',
    component: 'hal.wmba',
    event: 'ec_verified',
    details: '{"method":"\\\\_SB_.AMW0.WMBA","port":"0x300","magic":"BYDL"}',
    ciphertext: 'GTL1:3kP7mN2wX9vC5qL8zR1tB4yH6jD0sF2eU9aM3cV7xQ1rN',
  },
  {
    ts: '19:41:14',
    level: 'INFO',
    component: 'game_auto',
    event: 'game_started',
    details: '{"process":"cs2","profile":"gaming","refresh_hz":120,"win_lock":true}',
    ciphertext: 'GTL1:7zX4pL9vM2nK8wQ1rT5yB3jH6dS0fE2uA9cV4mN7xP1qW',
  },
  {
    ts: '19:41:48',
    level: 'WARN',
    component: 'plugin.battery_guard',
    event: 'threshold_reached',
    details: '{"level_pct":81,"threshold":80,"ac_online":true}',
    ciphertext: 'GTL1:5vB8nK2mQ4wR9xL1pZ7tH3yJ6dS0fA2eU8cM5vN1xP4qT',
  },
];
