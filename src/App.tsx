import React, { useEffect, useState } from 'react';
import {
  Activity,
  Cpu,
  Download,
  Fan,
  FileCode2,
  Keyboard,
  Menu,
  Moon,
  Palette,
  Pencil,
  Plus,
  Puzzle,
  ShieldCheck,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import { FanCurveEditor, interpolateCurve, type CurvePoint } from './components/FanCurveEditor';
import { LightingStudio } from './components/LightingStudio';
import { CodebaseExplorer } from './components/CodebaseExplorer';
import {
  EC_REGISTER_MAP,
  REPO_SYNTHESIS,
  SAMPLE_LOGS,
} from './data/hardwareSpec';

type SectionId =
  | 'overview'
  | 'cooling'
  | 'lighting'
  | 'automation'
  | 'security'
  | 'codebase';

const NAV_ITEMS: { id: SectionId; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'cooling', label: 'Cooling & Fans', icon: Fan },
  { id: 'lighting', label: 'Lighting Studio', icon: Palette },
  { id: 'automation', label: 'Power & Plugins', icon: Puzzle },
  { id: 'security', label: 'Security & Logs', icon: ShieldCheck },
  { id: 'codebase', label: 'Linux Codebase', icon: FileCode2 },
];

export default function App() {
  const [darkMode, setDarkMode] = useState<boolean>(true);
  const [section, setSection] = useState<SectionId>('overview');
  const [mobileNavOpen, setMobileNavOpen] = useState<boolean>(false);

  // Interactive Hardware State
  const [perfMode, setPerfMode] = useState<'quiet' | 'balanced' | 'gaming'>('balanced');
  const [fanProfile, setFanProfile] = useState<string>('balanced');
  const [prevFanProfile, setPrevFanProfile] = useState<string>('balanced');
  const [curvePoints, setCurvePoints] = useState<CurvePoint[]>([
    { temp: 42, pct: 0 },
    { temp: 55, pct: 30 },
    { temp: 68, pct: 48 },
    { temp: 78, pct: 68 },
    { temp: 88, pct: 88 },
  ]);
  const [testTemp, setTestTemp] = useState<number>(64);
  const [gpuMode, setGpuMode] = useState<'dgpu' | 'hybrid' | 'igpu'>('hybrid');
  const [usbSleepCharge, setUsbSleepCharge] = useState<boolean>(true);
  const [refreshHz, setRefreshHz] = useState<60 | 120>(120);
  const [winLock, setWinLock] = useState<boolean>(false);
  const [acOnline, setAcOnline] = useState<boolean>(true);

  // Editable Game Automation Profiles
  interface GameProfileRow {
    processKey: string;
    displayName: string;
    powerMode: 'quiet' | 'balanced' | 'gaming';
    fanProfile: 'oem_auto' | 'quiet' | 'balanced' | 'aggressive' | 'max';
    targetRefreshHz: 60 | 120;
    winKeyLock: boolean;
    enabled: boolean;
  }
  const [gameAutoEnabled, setGameAutoEnabled] = useState<boolean>(true);
  const [gameProfiles, setGameProfiles] = useState<GameProfileRow[]>([
    { processKey: 'cs2', displayName: 'Counter-Strike 2', powerMode: 'gaming', fanProfile: 'aggressive', targetRefreshHz: 120, winKeyLock: true, enabled: true },
    { processKey: 'cyberpunk2077.exe', displayName: 'Cyberpunk 2077', powerMode: 'gaming', fanProfile: 'aggressive', targetRefreshHz: 120, winKeyLock: true, enabled: true },
    { processKey: 'eldenring.exe', displayName: 'Elden Ring', powerMode: 'gaming', fanProfile: 'balanced', targetRefreshHz: 60, winKeyLock: true, enabled: true },
  ]);
  const [editingGameKey, setEditingGameKey] = useState<string | null>(null);
  const [gameForm, setGameForm] = useState<GameProfileRow>({
    processKey: '',
    displayName: '',
    powerMode: 'gaming',
    fanProfile: 'aggressive',
    targetRefreshHz: 120,
    winKeyLock: true,
    enabled: true,
  });

  // Extra 3 Hardware Keys
  type ExtraKeyAction = 'cycle_mode' | 'toggle_max_fan' | 'open_gui' | 'toggle_mecha' | 'toggle_refresh_hz' | 'toggle_win_lock';
  const [extraKeysEnabled, setExtraKeysEnabled] = useState<boolean>(true);
  const [extraKeys, setExtraKeys] = useState<{ slot: string; title: string; trigger: string; action: ExtraKeyAction }[]>([
    { slot: 'key_1', title: 'Extra Key 1', trigger: 'KEY_PROG1 / F15-F23', action: 'cycle_mode' },
    { slot: 'key_2', title: 'Extra Key 2', trigger: 'KEY_PROG2 / 0xE074', action: 'toggle_max_fan' },
    { slot: 'key_3', title: 'Extra Key 3', trigger: 'KEY_PROG3 / 0xE075', action: 'toggle_mecha' },
  ]);

  // Lighting state
  const [zones, setZones] = useState<[string, string, string, string]>([
    '#00DCFF',
    '#00DCFF',
    '#00DCFF',
    '#00DCFF',
  ]);
  const [kbMode, setKbMode] = useState<string>('always');
  const [kbMotion, setKbMotion] = useState<string>('none');
  const [kbBrightness, setKbBrightness] = useState<number>(210);
  const [mechaEnabled, setMechaEnabled] = useState<boolean>(true);
  const [mechaMode, setMechaMode] = useState<string>('always_on');
  const [mechaColor, setMechaColor] = useState<string>('#00DCFF');
  const [mechaBrightness, setMechaBrightness] = useState<number>(80);

  // Plugins & logs
  const [plugins, setPlugins] = useState([
    {
      id: 'builtin.battery_guard',
      name: 'Battery Longevity Guard',
      author: 'GT Book Linux Team',
      description: 'Alerts at 80% AC charge and drops panel refresh to 60 Hz on battery.',
      enabled: true,
    },
    {
      id: 'builtin.ac_switcher',
      name: 'AC / Battery Profile Switcher',
      author: 'GT Book Linux Team',
      description: 'Syncs powerprofilesctl and dims keyboard backlight on battery.',
      enabled: true,
    },
    {
      id: 'user.thermal_watch',
      name: 'Thermal Watchdog',
      author: 'User Plugin (~/.config/gtbook-cc/plugins)',
      description: 'Logs encrypted thermal warnings if CPU exceeds 88°C for 10 seconds.',
      enabled: false,
    },
  ]);
  const [decryptLogs, setDecryptLogs] = useState<boolean>(true);
  const [logLevelFilter, setLogLevelFilter] = useState<'ALL' | 'INFO' | 'WARN'>('ALL');

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [darkMode]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        setDarkMode((d) => !d);
      } else if (e.ctrlKey && ['1', '2', '3', '4', '5', '6'].includes(e.key)) {
        e.preventDefault();
        const item = NAV_ITEMS[Number(e.key) - 1];
        if (item) setSection(item.id);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const FAN_PRESET_POINTS: Record<string, CurvePoint[]> = {
    quiet: [
      { temp: 45, pct: 0 },
      { temp: 58, pct: 22 },
      { temp: 70, pct: 38 },
      { temp: 80, pct: 55 },
      { temp: 90, pct: 75 },
    ],
    balanced: [
      { temp: 42, pct: 0 },
      { temp: 55, pct: 30 },
      { temp: 68, pct: 48 },
      { temp: 78, pct: 68 },
      { temp: 88, pct: 88 },
    ],
    aggressive: [
      { temp: 40, pct: 20 },
      { temp: 55, pct: 38 },
      { temp: 68, pct: 58 },
      { temp: 78, pct: 78 },
      { temp: 86, pct: 100 },
    ],
  };

  const selectFanProfile = (profile: string) => {
    if (profile !== 'max') {
      setPrevFanProfile(profile);
    }
    setFanProfile(profile);
    if (FAN_PRESET_POINTS[profile]) {
      setCurvePoints(FAN_PRESET_POINTS[profile]);
    }
  };

  const toggleMaxFan = () => {
    if (fanProfile === 'max') {
      selectFanProfile(prevFanProfile === 'max' ? 'oem_auto' : prevFanProfile);
    } else {
      setPrevFanProfile(fanProfile);
      setFanProfile('max');
    }
  };

  const triggerExtraKeyAction = (action: ExtraKeyAction) => {
    if (action === 'cycle_mode') {
      setPerfMode((m) => (m === 'quiet' ? 'balanced' : m === 'balanced' ? 'gaming' : 'quiet'));
    } else if (action === 'toggle_max_fan') {
      toggleMaxFan();
    } else if (action === 'toggle_mecha') {
      setMechaEnabled((v) => !v);
    } else if (action === 'toggle_refresh_hz') {
      setRefreshHz((h) => (h === 120 ? 60 : 120));
    } else if (action === 'toggle_win_lock') {
      setWinLock((w) => !w);
    } else if (action === 'open_gui') {
      setSection('overview');
    }
  };

  const computedFanDuty =
    fanProfile === 'max'
      ? 100
      : fanProfile === 'oem_auto'
      ? perfMode === 'gaming'
        ? 68
        : perfMode === 'balanced'
        ? 44
        : 28
      : interpolateCurve(testTemp, curvePoints);

  const cpuFanRpm = Math.round(computedFanDuty * 48);
  const gpuFanRpm = Math.round(computedFanDuty * 50);
  const cpuTemp = perfMode === 'gaming' ? testTemp + 4 : perfMode === 'quiet' ? Math.max(38, testTemp - 8) : testTemp;
  const gpuTemp = Math.max(34, cpuTemp - 6);

  const activeNav = NAV_ITEMS.find((n) => n.id === section)!;

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shrink-0">
        <div className="h-16 px-5 flex items-center gap-2.5 border-b border-slate-200 dark:border-slate-800">
          <Cpu className="w-5 h-5 text-sky-600 dark:text-sky-400 shrink-0" />
          <span className="font-display font-semibold text-sm tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap">
            GT Book Linux
          </span>
        </div>

        <nav className="flex-1 p-3 space-y-1" aria-label="Primary sections">
          {NAV_ITEMS.map((item, idx) => {
            const Icon = item.icon;
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-md text-sm transition-colors focus-visible:outline-2 focus-visible:outline-sky-500 ${
                  active
                    ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 font-medium'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/60 hover:text-slate-900 dark:hover:text-slate-100'
                }`}
              >
                <span className="flex items-center gap-3 whitespace-nowrap">
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </span>
                <span className="text-[11px] font-mono text-slate-400">
                  ^{idx + 1}
                </span>
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
          <button
            type="button"
            onClick={() => setDarkMode((d) => !d)}
            className="w-full flex items-center justify-between px-3 py-2 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <span className="flex items-center gap-2">
              {darkMode ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
              <span>{darkMode ? 'Dark Mode' : 'Light Mode'}</span>
            </span>
            <span className="font-mono text-[11px] text-slate-400">Ctrl+D</span>
          </button>
          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
            GTK4 + Libadwaita native UI · Python HAL · gtbook group
          </p>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="w-64 bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800 p-4 flex flex-col justify-between">
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="font-display font-semibold text-sm">GT Book Linux</span>
                <button
                  type="button"
                  onClick={() => setMobileNavOpen(false)}
                  aria-label="Close navigation"
                  className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <nav className="space-y-1">
                {NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setSection(item.id);
                        setMobileNavOpen(false);
                      }}
                      className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-sm ${
                        section === item.id
                          ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 font-medium'
                          : 'text-slate-600 dark:text-slate-400'
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </nav>
            </div>
            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded border border-slate-200 dark:border-slate-700 text-xs"
            >
              {darkMode ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
              <span>Switch to {darkMode ? 'Light' : 'Dark'}</span>
            </button>
          </div>
          <div
            className="flex-1 bg-black/40"
            onClick={() => setMobileNavOpen(false)}
          />
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar Contract: Breadcrumb on left, 1 primary action on right */}
        <header className="h-16 px-6 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex items-center justify-between gap-8 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
              className="md:hidden p-2 rounded border border-slate-200 dark:border-slate-700"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 text-sm truncate">
              <span className="font-display font-semibold text-slate-900 dark:text-slate-100 whitespace-nowrap">
                Infinix GT Book
              </span>
              <span className="text-slate-400" aria-hidden="true">/</span>
              <span className="text-slate-600 dark:text-slate-300 truncate">
                {activeNav.label}
              </span>
            </div>
          </div>

          <a
            href="/api/project/download"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-sky-600 hover:bg-sky-700 text-white text-xs font-medium transition-colors whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-sky-500"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download Linux App</span>
          </a>
        </header>

        <main className="flex-1 p-6 md:p-8 max-w-6xl w-full mx-auto space-y-8">
          {section === 'overview' && (
            <>
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                <div>
                  <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                    Unified Linux Control Center
                  </h1>
                  <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                    Synthesizing WMBA ACPI EC, BYD USB HID, SerialIoUart1 Mecha Bar, custom fan curves, and game automation into a native GTK4/Libadwaita suite.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-200/70 dark:bg-slate-800">
                    {(['quiet', 'balanced', 'gaming'] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setPerfMode(m)}
                        className={`px-3 py-1.5 text-xs font-medium rounded-md capitalize transition-colors whitespace-nowrap ${
                          perfMode === m
                            ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 shadow-sm'
                            : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={toggleMaxFan}
                    className={`px-3 py-2 text-xs font-medium rounded-lg border transition-colors whitespace-nowrap ${
                      fanProfile === 'max'
                        ? 'border-sky-600 bg-sky-600 text-white'
                        : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200'
                    }`}
                  >
                    {fanProfile === 'max' ? 'Max Fan: ON (144/183)' : 'Max Fan Boost'}
                  </button>
                </div>
              </div>

              {/* 4-column metric strip */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">CPU Thermal</div>
                  <div className="mt-2 text-2xl font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                    {cpuTemp}°C
                  </div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400 font-mono tabular-nums">
                    EC 0x56 · Fan {cpuFanRpm} RPM
                  </div>
                </div>

                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">GPU Thermal</div>
                  <div className="mt-2 text-2xl font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                    {gpuTemp}°C
                  </div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400 font-mono tabular-nums">
                    MUX {gpuMode.toUpperCase()} · Fan {gpuFanRpm} RPM
                  </div>
                </div>

                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Power & Battery</div>
                  <div className="mt-2 text-2xl font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                    {acOnline ? '+34.2 W' : '-18.4 W'}
                  </div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400 font-mono tabular-nums">
                    {acOnline ? 'AC Connected' : 'On Battery'} · Health 96.4%
                  </div>
                </div>

                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Display & Security</div>
                  <div className="mt-2 text-2xl font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                    {refreshHz} Hz
                  </div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400 font-mono">
                    Group gtbook · AES-256-GCM
                  </div>
                </div>
              </div>

              {/* 5-Repo Synthesis Table */}
              <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 overflow-hidden">
                <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
                  <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                    Analyzed Repositories & Unified Architecture
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Every hardware protocol, EC register, and user feature synthesized into modular Python subsystems
                  </p>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 dark:bg-slate-950/60 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                      <tr>
                        <th className="py-3 px-5 font-medium">Repository</th>
                        <th className="py-3 px-5 font-medium">Extracted Capabilities</th>
                        <th className="py-3 px-5 font-medium">Target Linux Module</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {REPO_SYNTHESIS.map((row) => (
                        <tr key={row.repository} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/30">
                          <td className="py-3.5 px-5 font-mono text-slate-900 dark:text-slate-100 whitespace-nowrap">
                            {row.repository}
                          </td>
                          <td className="py-3.5 px-5 text-slate-600 dark:text-slate-300">
                            {row.keyContribution}
                          </td>
                          <td className="py-3.5 px-5 font-mono text-sky-700 dark:text-sky-400">
                            {row.integratedModule}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {/* Verified EC Register Map */}
              <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 overflow-hidden">
                <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
                  <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                    Allowlisted EC RAM Register Map (GL613 / BYD N16)
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 dark:bg-slate-950/60 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                      <tr>
                        <th className="py-2.5 px-5 font-medium">Address</th>
                        <th className="py-2.5 px-5 font-medium">Register</th>
                        <th className="py-2.5 px-5 font-medium">Access</th>
                        <th className="py-2.5 px-5 font-medium">Function</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {EC_REGISTER_MAP.map((reg) => (
                        <tr key={reg.address}>
                          <td className="py-2.5 px-5 font-mono tabular-nums text-sky-700 dark:text-sky-400 whitespace-nowrap">
                            {reg.address}
                          </td>
                          <td className="py-2.5 px-5 font-mono text-slate-900 dark:text-slate-100 whitespace-nowrap">
                            {reg.name}
                          </td>
                          <td className="py-2.5 px-5 font-mono text-slate-500 dark:text-slate-400">
                            {reg.access}
                          </td>
                          <td className="py-2.5 px-5 text-slate-600 dark:text-slate-300">
                            {reg.description}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}

          {section === 'cooling' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  Cooling, Fan Curves & GPU MUX
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                  Interactive 5-point thermal curve with 3°C downward hysteresis and EC 0x41 cold-boot disarm safety.
                </p>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="lg:col-span-2 border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h2 className="text-base font-semibold">Custom Fan Curve Governor</h2>
                    <div className="flex flex-wrap items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
                      {(['oem_auto', 'quiet', 'balanced', 'aggressive', 'custom', 'max'] as const).map((p) => (
                        <button
                          key={p}
                          type="button"
                          onClick={() => selectFanProfile(p)}
                          className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                            fanProfile === p
                              ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 shadow-sm'
                              : 'text-slate-600 dark:text-slate-400'
                          }`}
                        >
                          {p === 'oem_auto' ? 'OEM Auto' : p === 'max' ? 'Max Boost' : p.charAt(0).toUpperCase() + p.slice(1)}
                        </button>
                      ))}
                    </div>
                  </div>

                  <FanCurveEditor
                    points={curvePoints}
                    onChange={(pts) => {
                      setFanProfile('custom');
                      setCurvePoints(pts);
                    }}
                    testTemp={testTemp}
                    onTestTempChange={setTestTemp}
                    hysteresisC={3}
                  />
                </div>

                <div className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-6">
                  <div>
                    <h3 className="text-sm font-semibold mb-3">GPU MUX Topology (EC 0xC0)</h3>
                    <div className="space-y-2">
                      {(
                        [
                          ['dgpu', 'dGPU Only (0xC0=1)'],
                          ['hybrid', 'Hybrid Dynamic (0xC0=2)'],
                          ['igpu', 'iGPU Only (0xC0=3)'],
                        ] as const
                      ).map(([val, label]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => setGpuMode(val)}
                          className={`w-full text-left px-3 py-2.5 rounded border text-xs font-medium transition-colors ${
                            gpuMode === val
                              ? 'border-sky-600 bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300'
                              : 'border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300'
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="pt-4 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium">USB Sleep Charging</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 font-mono">
                        EC 0x4E = {usbSleepCharge ? '2' : '0'}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setUsbSleepCharge((v) => !v)}
                      className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
                        usbSleepCharge
                          ? 'bg-sky-600 text-white'
                          : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      {usbSleepCharge ? 'Enabled' : 'Disabled'}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {section === 'lighting' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  Lighting Studio & Mecha Bar
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                  Configure 4-zone USB HID keyboard lighting, custom software motions, designer presets, and SerialIoUart1 rear Mecha Bar frames.
                </p>
              </div>
              <LightingStudio
                zones={zones}
                onZonesChange={setZones}
                kbMode={kbMode}
                onKbModeChange={setKbMode}
                kbMotion={kbMotion}
                onKbMotionChange={setKbMotion}
                kbBrightness={kbBrightness}
                onKbBrightnessChange={setKbBrightness}
                mechaEnabled={mechaEnabled}
                onMechaEnabledChange={setMechaEnabled}
                mechaMode={mechaMode}
                onMechaModeChange={setMechaMode}
                mechaColor={mechaColor}
                onMechaColorChange={setMechaColor}
                mechaBrightness={mechaBrightness}
                onMechaBrightnessChange={setMechaBrightness}
              />
            </div>
          )}

          {section === 'automation' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  Power, Display & Modular Plugins
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                  AC/Battery automation, refresh rate switching, Super-key gaming guard, and fault-isolated plugins.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-5">
                  <h2 className="text-base font-semibold">Power & Display Controls</h2>

                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium">Power Source Simulation</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        Triggers AC / Battery plugin hooks
                      </div>
                    </div>
                    <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
                      <button
                        type="button"
                        onClick={() => {
                          setAcOnline(true);
                          setRefreshHz(120);
                        }}
                        className={`px-3 py-1 text-xs font-medium rounded-md ${
                          acOnline ? 'bg-white dark:bg-slate-950 shadow-sm' : 'text-slate-500'
                        }`}
                      >
                        AC Power
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setAcOnline(false);
                          setRefreshHz(60);
                        }}
                        className={`px-3 py-1 text-xs font-medium rounded-md ${
                          !acOnline ? 'bg-white dark:bg-slate-950 shadow-sm' : 'text-slate-500'
                        }`}
                      >
                        Battery
                      </button>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium">Panel Refresh Rate</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        xrandr / kscreen-doctor / wlr-randr
                      </div>
                    </div>
                    <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
                      {([60, 120] as const).map((hz) => (
                        <button
                          key={hz}
                          type="button"
                          onClick={() => setRefreshHz(hz)}
                          className={`px-3 py-1 text-xs font-mono font-medium rounded-md ${
                            refreshHz === hz
                              ? 'bg-white dark:bg-slate-950 shadow-sm'
                              : 'text-slate-500'
                          }`}
                        >
                          {hz} Hz
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium">Super / Windows Key Lock</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        Prevents accidental GNOME/KDE overlay triggers
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setWinLock((v) => !v)}
                      className={`px-3 py-1.5 text-xs font-medium rounded-md ${
                        winLock
                          ? 'bg-sky-600 text-white'
                          : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      {winLock ? 'Locked' : 'Unlocked'}
                    </button>
                  </div>
                </section>

                <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-base font-semibold">Plugin Manager</h2>
                    <span className="text-xs font-mono text-slate-500 dark:text-slate-400">
                      {plugins.filter((p) => p.enabled).length}/{plugins.length} active
                    </span>
                  </div>
                  <div className="divide-y divide-slate-100 dark:divide-slate-800">
                    {plugins.map((plg) => (
                      <div key={plg.id} className="py-3 flex items-start justify-between gap-4">
                        <div className="space-y-0.5">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {plg.name}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400">
                            {plg.description}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            {plg.id} · {plg.author}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setPlugins((prev) =>
                              prev.map((p) =>
                                p.id === plg.id ? { ...p, enabled: !p.enabled } : p
                              )
                            )
                          }
                          className={`px-3 py-1.5 text-xs font-medium rounded-md shrink-0 ${
                            plg.enabled
                              ? 'bg-sky-600 text-white'
                              : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                          }`}
                        >
                          {plg.enabled ? 'Enabled' : 'Disabled'}
                        </button>
                      </div>
                    ))}
                  </div>
                </section>
              </div>

              {/* Editable Game Automations */}
              <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <h2 className="text-base font-semibold">Editable Game Automations</h2>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                      Add, edit, toggle, or remove native Linux and Proton game rules. Pre-game hardware state restores on exit.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setGameAutoEnabled((v) => !v)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-md ${
                      gameAutoEnabled
                        ? 'bg-sky-600 text-white'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    {gameAutoEnabled ? 'Automation: ON' : 'Automation: OFF'}
                  </button>
                </div>

                {/* Add / Edit Inline Form */}
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 p-4 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
                  <input
                    type="text"
                    placeholder="Display Name (e.g. Dota 2)"
                    value={gameForm.displayName}
                    onChange={(e) => setGameForm((f) => ({ ...f, displayName: e.target.value }))}
                    className="px-3 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  />
                  <input
                    type="text"
                    placeholder="Process (e.g. dota2)"
                    value={gameForm.processKey}
                    onChange={(e) => setGameForm((f) => ({ ...f, processKey: e.target.value }))}
                    className="px-3 py-1.5 text-xs font-mono rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  />
                  <select
                    value={gameForm.powerMode}
                    onChange={(e) => setGameForm((f) => ({ ...f, powerMode: e.target.value as GameProfileRow['powerMode'] }))}
                    aria-label="Game power mode"
                    className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  >
                    <option value="quiet">Power: Quiet</option>
                    <option value="balanced">Power: Balanced</option>
                    <option value="gaming">Power: Gaming</option>
                  </select>
                  <select
                    value={gameForm.fanProfile}
                    onChange={(e) => setGameForm((f) => ({ ...f, fanProfile: e.target.value as GameProfileRow['fanProfile'] }))}
                    aria-label="Game fan profile"
                    className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  >
                    <option value="oem_auto">Fan: OEM Auto</option>
                    <option value="quiet">Fan: Quiet</option>
                    <option value="balanced">Fan: Balanced</option>
                    <option value="aggressive">Fan: Aggressive</option>
                    <option value="max">Fan: Max Boost</option>
                  </select>
                  <select
                    value={gameForm.targetRefreshHz}
                    onChange={(e) => setGameForm((f) => ({ ...f, targetRefreshHz: Number(e.target.value) as 60 | 120 }))}
                    aria-label="Game refresh rate"
                    className="px-2.5 py-1.5 text-xs font-mono rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  >
                    <option value={120}>120 Hz</option>
                    <option value={60}>60 Hz</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => {
                      const key = gameForm.processKey.trim().toLowerCase();
                      if (!key) return;
                      const entry: GameProfileRow = {
                        ...gameForm,
                        processKey: key,
                        displayName: gameForm.displayName.trim() || key,
                      };
                      setGameProfiles((prev) => {
                        const filtered = prev.filter(
                          (g) => g.processKey !== (editingGameKey ?? key) && g.processKey !== key
                        );
                        return [...filtered, entry].sort((a, b) => a.displayName.localeCompare(b.displayName));
                      });
                      setEditingGameKey(null);
                      setGameForm({
                        processKey: '',
                        displayName: '',
                        powerMode: 'gaming',
                        fanProfile: 'aggressive',
                        targetRefreshHz: 120,
                        winKeyLock: true,
                        enabled: true,
                      });
                    }}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded bg-sky-600 hover:bg-sky-700 text-white"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>{editingGameKey ? 'Update Game' : 'Add Game'}</span>
                  </button>
                </div>

                <div className="divide-y divide-slate-100 dark:divide-slate-800">
                  {gameProfiles.map((g) => (
                    <div key={g.processKey} className="py-3 flex flex-wrap items-center justify-between gap-4">
                      <div>
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                          {g.displayName}
                        </div>
                        <div className="text-xs font-mono text-slate-500 dark:text-slate-400">
                          {g.processKey} · {g.powerMode} · fan:{g.fanProfile} · {g.targetRefreshHz} Hz
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setGameProfiles((prev) =>
                              prev.map((item) =>
                                item.processKey === g.processKey ? { ...item, enabled: !item.enabled } : item
                              )
                            )
                          }
                          className={`px-2.5 py-1 text-xs rounded ${
                            g.enabled
                              ? 'bg-sky-600 text-white'
                              : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                          }`}
                        >
                          {g.enabled ? 'Active' : 'Paused'}
                        </button>
                        <button
                          type="button"
                          aria-label={`Edit ${g.displayName}`}
                          onClick={() => {
                            setEditingGameKey(g.processKey);
                            setGameForm(g);
                          }}
                          className="p-1.5 rounded border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${g.displayName}`}
                          onClick={() =>
                            setGameProfiles((prev) => prev.filter((item) => item.processKey !== g.processKey))
                          }
                          className="p-1.5 rounded border border-slate-200 dark:border-slate-700 hover:bg-red-50 dark:hover:bg-red-950/40 text-red-600 dark:text-red-400"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Extra 3 Hardware Keys */}
              <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-center gap-2.5">
                    <Keyboard className="w-4 h-4 text-sky-600 dark:text-sky-400" />
                    <div>
                      <h2 className="text-base font-semibold">3 Extra Hardware Keys (evdev + hwdb + EC 0x40)</h2>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        Supports F15–F23 Windows mode keys, KEY_PROG1–3, raw AT scancodes, and Capture Key binding in GTK4.
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setExtraKeysEnabled((v) => !v)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-md ${
                      extraKeysEnabled
                        ? 'bg-sky-600 text-white'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    {extraKeysEnabled ? 'Listener: ON' : 'Listener: OFF'}
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {extraKeys.map((k) => (
                    <div
                      key={k.slot}
                      className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 space-y-3"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-medium">{k.title}</span>
                        <span className="text-[11px] font-mono text-sky-700 dark:text-sky-400">{k.trigger}</span>
                      </div>
                      <select
                        value={k.action}
                        aria-label={`${k.title} action`}
                        onChange={(e) =>
                          setExtraKeys((prev) =>
                            prev.map((item) =>
                              item.slot === k.slot ? { ...item, action: e.target.value as ExtraKeyAction } : item
                            )
                          )
                        }
                        className="w-full px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                      >
                        <option value="cycle_mode">Cycle Quiet / Balanced / Gaming</option>
                        <option value="toggle_max_fan">Toggle Max Fan Boost</option>
                        <option value="toggle_mecha">Toggle Rear Mecha Bar</option>
                        <option value="toggle_refresh_hz">Toggle 60 Hz / 120 Hz</option>
                        <option value="toggle_win_lock">Toggle Super Key Lock</option>
                        <option value="open_gui">Open Control Center</option>
                      </select>
                      <button
                        type="button"
                        disabled={!extraKeysEnabled}
                        onClick={() => triggerExtraKeyAction(k.action)}
                        className="w-full px-3 py-1.5 text-xs font-medium rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
                      >
                        Simulate Key Press
                      </button>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          {section === 'security' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  Hardware Security & Encrypted Logs
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                  Least-privilege gtbook group model (0660 udev/systemd), EC write allowlist, and AES-256-GCM diagnostic records.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Hardware Group</div>
                  <div className="mt-1.5 text-lg font-mono font-semibold">gtbook (0660)</div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Replaces insecure 0666 world-writable permissions on /proc/acpi/call, hidraw, and ttyS4.
                  </p>
                </div>
                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Encrypted Log Cipher</div>
                  <div className="mt-1.5 text-lg font-mono font-semibold">AES-256-GCM</div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    PBKDF2-HMAC-SHA256 machine-bound key (0600) with per-record 96-bit nonce and tamper detection.
                  </p>
                </div>
                <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Daemon IPC</div>
                  <div className="mt-1.5 text-lg font-mono font-semibold">Unix Socket (0600)</div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    $XDG_RUNTIME_DIR/gtbook-cc.sock connects GTK4 UI, CLI, and AppIndicator3 tray safely.
                  </p>
                </div>
              </div>

              <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 overflow-hidden">
                <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <h2 className="text-base font-semibold">Local Diagnostic Log Inspector</h2>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      CLI equivalent: <code className="font-mono">gtbook-cc logs --decrypt</code>
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
                      {(['ALL', 'INFO', 'WARN'] as const).map((lvl) => (
                        <button
                          key={lvl}
                          type="button"
                          onClick={() => setLogLevelFilter(lvl)}
                          className={`px-2.5 py-1 text-xs font-mono rounded-md ${
                            logLevelFilter === lvl
                              ? 'bg-white dark:bg-slate-950 shadow-sm'
                              : 'text-slate-500'
                          }`}
                        >
                          {lvl}
                        </button>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={() => setDecryptLogs((v) => !v)}
                      className="px-3 py-1.5 text-xs font-medium rounded-md bg-sky-600 text-white hover:bg-sky-700"
                    >
                      {decryptLogs ? 'Show Ciphertext' : 'Decrypt Logs'}
                    </button>
                  </div>
                </div>

                <div className="p-4 bg-slate-50 dark:bg-slate-950 font-mono text-xs space-y-2 overflow-x-auto">
                  {SAMPLE_LOGS.filter(
                    (r) => logLevelFilter === 'ALL' || r.level === logLevelFilter
                  ).map((rec, i) => (
                    <div key={i} className="leading-relaxed">
                      {decryptLogs ? (
                        <span className="text-slate-800 dark:text-slate-200">
                          <span className="text-slate-400">[{rec.ts}]</span>{' '}
                          <span
                            className={
                              rec.level === 'WARN'
                                ? 'text-amber-600 dark:text-amber-400'
                                : 'text-emerald-600 dark:text-emerald-400'
                            }
                          >
                            {rec.level}
                          </span>{' '}
                          <span className="text-sky-600 dark:text-sky-400">{rec.component}</span>:{' '}
                          {rec.event} <span className="text-slate-500">{rec.details}</span>
                        </span>
                      ) : (
                        <span className="text-slate-500 break-all">{rec.ciphertext}</span>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          {section === 'codebase' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  Linux Application Source & Documentation
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                  Inspect every Python backend, GTK4/Libadwaita UI, systemd/udev packaging file, installer script, and DOCUMENTATION.md, or download the complete package.
                </p>
              </div>
              <CodebaseExplorer />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
