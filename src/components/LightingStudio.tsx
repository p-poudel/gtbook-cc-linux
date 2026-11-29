import React from 'react';
import { DESIGNER_PRESETS, type LightingPreset } from '../data/hardwareSpec';

interface LightingStudioProps {
  zones: [string, string, string, string];
  onZonesChange: (zones: [string, string, string, string]) => void;
  kbMode: string;
  onKbModeChange: (mode: string) => void;
  kbMotion: string;
  onKbMotionChange: (motion: string) => void;
  kbBrightness: number;
  onKbBrightnessChange: (val: number) => void;
  mechaEnabled: boolean;
  onMechaEnabledChange: (enabled: boolean) => void;
  mechaMode: string;
  onMechaModeChange: (mode: string) => void;
  mechaColor: string;
  onMechaColorChange: (color: string) => void;
  mechaBrightness: number;
  onMechaBrightnessChange: (val: number) => void;
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  const n = parseInt(clean.length === 6 ? clean : '00DCFF', 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function formatHex(bytes: number[]): string {
  return bytes.map((b) => b.toString(16).padStart(2, '0').toUpperCase()).join(' ');
}

export const LightingStudio: React.FC<LightingStudioProps> = ({
  zones,
  onZonesChange,
  kbMode,
  onKbModeChange,
  kbMotion,
  onKbMotionChange,
  kbBrightness,
  onKbBrightnessChange,
  mechaEnabled,
  onMechaEnabledChange,
  mechaMode,
  onMechaModeChange,
  mechaColor,
  onMechaColorChange,
  mechaBrightness,
  onMechaBrightnessChange,
}) => {
  const applyPreset = (preset: LightingPreset) => {
    onZonesChange([...preset.zones] as [string, string, string, string]);
    onKbModeChange('always');
    onKbMotionChange('none');
    onMechaEnabledChange(true);
    onMechaColorChange(preset.mechaColor);
    onMechaModeChange(preset.mechaMode);
  };

  // Compute live BYD HID Zone 1 packet (first 12 bytes + byte 63 checksum)
  const [kr, kg, kb] = hexToRgb(zones[0]);
  const hidPacket = new Array(64).fill(0);
  hidPacket[0] = 0x06;
  hidPacket[1] = 0x60; // CMD 6 (Zones 1-2), offset 0, mode 0
  hidPacket[2] = 0x04;
  hidPacket[7] = kr;
  hidPacket[8] = kg;
  hidPacket[9] = kb;
  hidPacket[10] = kbBrightness;
  let sum = 0;
  for (let i = 1; i < 63; i++) sum += hidPacket[i];
  hidPacket[63] = sum & 0xff;

  // Compute live 17-byte SerialIoUart1 Mecha Bar packet
  const [mr, mg, mb] = hexToRgb(mechaColor);
  const mechaModeMap: Record<string, number> = {
    off: 0,
    always_on: 1,
    breath: 2,
    rhythm: 3,
    jump: 4,
    round: 5,
    cover: 6,
    slice: 7,
    balance: 8,
    game: 9,
  };
  const uartPacket = new Array(17).fill(0);
  uartPacket[0] = 0x34;
  uartPacket[1] = 0x0e;
  uartPacket[2] = mechaEnabled ? (mechaModeMap[mechaMode] ?? 1) : 0;
  uartPacket[3] = mr;
  uartPacket[5] = mg;
  uartPacket[7] = mb;
  uartPacket[9] = 1;
  uartPacket[10] = Math.round(mechaBrightness * 0.44) & 0xff;

  return (
    <div className="space-y-8">
      {/* Live Chassis Preview */}
      <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Hardware Lighting Preview
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              4-Zone BYD USB Keyboard (340E:8002) and Rear Mecha Bar (SerialIoUart1)
            </p>
          </div>
          <span className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
            KB {Math.round((kbBrightness / 255) * 100)}% · Mecha {mechaEnabled ? `${mechaBrightness}%` : 'Off'}
          </span>
        </div>

        {/* Visual Keyboard 4-zone strip */}
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-2 p-3 rounded-lg bg-slate-950 border border-slate-800">
            {zones.map((color, idx) => (
              <div key={idx} className="space-y-2">
                <div
                  className="h-10 rounded transition-colors duration-150"
                  style={{
                    backgroundColor: kbMode === 'off' ? '#1e293b' : color,
                    opacity: kbMode === 'off' ? 0.4 : Math.max(0.2, kbBrightness / 255),
                  }}
                />
                <div className="flex items-center justify-between text-xs font-mono text-slate-400">
                  <span>Zone {idx + 1}</span>
                  <span>{color.toUpperCase()}</span>
                </div>
              </div>
            ))}
          </div>

          {/* Rear Mecha Bar Strip */}
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center gap-4">
            <span className="text-xs font-mono text-slate-400 whitespace-nowrap shrink-0">
              Mecha Bar
            </span>
            <div
              className="h-3 flex-1 rounded-sm transition-colors duration-150"
              style={{
                backgroundColor: mechaEnabled ? mechaColor : '#1e293b',
                opacity: mechaEnabled ? Math.max(0.2, mechaBrightness / 100) : 0.35,
              }}
            />
            <span className="text-xs font-mono text-slate-400 whitespace-nowrap shrink-0">
              {mechaEnabled ? mechaMode.replace('_', ' ') : 'off'}
            </span>
          </div>
        </div>
      </section>

      {/* Designer Presets */}
      <section className="space-y-3">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Designer Lighting Presets
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {DESIGNER_PRESETS.map((preset) => (
            <button
              key={preset.name}
              type="button"
              onClick={() => applyPreset(preset)}
              className="text-left p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 hover:border-sky-600 dark:hover:border-sky-500 transition-colors focus-visible:outline-2 focus-visible:outline-sky-500"
            >
              <div className="flex items-center justify-between gap-2 mb-2">
                <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  {preset.name}
                </span>
                <div className="flex items-center gap-1">
                  {preset.zones.map((c, i) => (
                    <span
                      key={i}
                      className="w-3 h-3 rounded-sm"
                      style={{ backgroundColor: c }}
                    />
                  ))}
                </div>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {preset.description}
              </p>
            </button>
          ))}
        </div>
      </section>

      {/* Controls Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-5 space-y-4">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            4-Zone Keyboard Controls
          </h3>
          <div className="grid grid-cols-2 gap-3">
            {zones.map((color, idx) => (
              <label
                key={idx}
                className="flex items-center justify-between px-3 py-2 rounded border border-slate-200 dark:border-slate-800 text-xs"
              >
                <span className="text-slate-700 dark:text-slate-300">Zone {idx + 1}</span>
                <input
                  type="color"
                  value={color}
                  onChange={(e) => {
                    const next = [...zones] as [string, string, string, string];
                    next[idx] = e.target.value;
                    onZonesChange(next);
                  }}
                  className="w-7 h-6 bg-transparent border-0 cursor-pointer"
                />
              </label>
            ))}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                Hardware Effect
              </label>
              <select
                value={kbMode}
                onChange={(e) => onKbModeChange(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100"
              >
                <option value="always">Static / Zones</option>
                <option value="breath">Breath</option>
                <option value="gradual">Gradual</option>
                <option value="rainbow">Rainbow</option>
                <option value="flow">Flow</option>
                <option value="wave">Wave</option>
                <option value="off">Off</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                Software 4-Zone Motion
              </label>
              <select
                value={kbMotion}
                onChange={(e) => onKbMotionChange(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100"
              >
                <option value="none">None (Hardware)</option>
                <option value="MagneticSlingshot">Magnetic Slingshot</option>
                <option value="ChromaticRelay">Chromatic Relay</option>
                <option value="TimeFracture">Time Fracture</option>
                <option value="OrbitalEclipse">Orbital Eclipse</option>
              </select>
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <span className="text-slate-500 dark:text-slate-400 whitespace-nowrap">Brightness</span>
            <input
              type="range"
              min={0}
              max={255}
              value={kbBrightness}
              onChange={(e) => onKbBrightnessChange(Number(e.target.value))}
              className="w-full accent-sky-600"
            />
            <span className="font-mono tabular-nums w-12 text-right text-slate-800 dark:text-slate-200">
              {kbBrightness}/255
            </span>
          </div>
        </section>

        <section className="border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Rear Mecha Bar (UART)
            </h3>
            <button
              type="button"
              onClick={() => onMechaEnabledChange(!mechaEnabled)}
              className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
                mechaEnabled
                  ? 'bg-sky-600 text-white'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
              }`}
            >
              {mechaEnabled ? 'Enabled' : 'Disabled'}
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                UART Effect Mode
              </label>
              <select
                value={mechaMode}
                onChange={(e) => onMechaModeChange(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100"
              >
                <option value="always_on">Always On</option>
                <option value="breath">Breath</option>
                <option value="rhythm">Audio Rhythm</option>
                <option value="jump">Jump</option>
                <option value="round">Round</option>
                <option value="cover">Cover</option>
                <option value="slice">Slice</option>
                <option value="balance">Balance</option>
                <option value="game">Game</option>
              </select>
            </div>
            <label className="flex flex-col justify-end">
              <span className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                Strip Color
              </span>
              <div className="flex items-center justify-between px-3 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950">
                <span className="text-xs font-mono text-slate-700 dark:text-slate-300">
                  {mechaColor.toUpperCase()}
                </span>
                <input
                  type="color"
                  value={mechaColor}
                  onChange={(e) => onMechaColorChange(e.target.value)}
                  className="w-7 h-6 bg-transparent border-0 cursor-pointer"
                />
              </div>
            </label>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <span className="text-slate-500 dark:text-slate-400 whitespace-nowrap">Brightness</span>
            <input
              type="range"
              min={0}
              max={100}
              value={mechaBrightness}
              onChange={(e) => onMechaBrightnessChange(Number(e.target.value))}
              className="w-full accent-sky-600"
            />
            <span className="font-mono tabular-nums w-12 text-right text-slate-800 dark:text-slate-200">
              {mechaBrightness}%
            </span>
          </div>

          <div className="pt-2 border-t border-slate-100 dark:border-slate-800 space-y-2">
            <div className="text-xs text-slate-500 dark:text-slate-400">
              Live Wire Frames (64B HID Zone 1 / 17B UART)
            </div>
            <pre className="text-[11px] font-mono tabular-nums bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded p-2.5 overflow-x-auto text-slate-700 dark:text-slate-300">
              HID : {formatHex(hidPacket.slice(0, 12))} … {hidPacket[63].toString(16).padStart(2, '0').toUpperCase()}
              {'\n'}UART: {formatHex(uartPacket)}
            </pre>
          </div>
        </section>
      </div>
    </div>
  );
};
