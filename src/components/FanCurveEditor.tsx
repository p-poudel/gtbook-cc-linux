import React, { useRef, useState } from 'react';

export interface CurvePoint {
  temp: number;
  pct: number;
}

interface FanCurveEditorProps {
  points: CurvePoint[];
  onChange: (points: CurvePoint[]) => void;
  testTemp: number;
  onTestTempChange: (temp: number) => void;
  hysteresisC: number;
}

export function interpolateCurve(temp: number, pts: CurvePoint[]): number {
  const sorted = [...pts].sort((a, b) => a.temp - b.temp);
  if (sorted.length === 0) return 50;
  if (temp <= sorted[0].temp) return sorted[0].pct;
  if (temp >= sorted[sorted.length - 1].temp) return sorted[sorted.length - 1].pct;
  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i];
    const b = sorted[i + 1];
    if (temp >= a.temp && temp <= b.temp) {
      const ratio = b.temp === a.temp ? 0 : (temp - a.temp) / (b.temp - a.temp);
      return Math.round(a.pct + ratio * (b.pct - a.pct));
    }
  }
  return sorted[sorted.length - 1].pct;
}

export const FanCurveEditor: React.FC<FanCurveEditorProps> = ({
  points,
  onChange,
  testTemp,
  onTestTempChange,
  hysteresisC,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [draggingIdx, setDraggingIdx] = useState<number | null>(null);

  const width = 620;
  const height = 220;
  const padL = 44;
  const padR = 20;
  const padT = 16;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const toX = (t: number) => padL + ((t - 30) / 70) * plotW;
  const toY = (p: number) => padT + (1 - p / 100) * plotH;

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (draggingIdx === null || !svgRef.current) return;
    const rect = svgRef.current.getBoundingClientRect();
    const scaleX = width / rect.width;
    const scaleY = height / rect.height;
    const x = (e.clientX - rect.left) * scaleX;
    const y = (e.clientY - rect.top) * scaleY;

    let temp = Math.round(30 + ((x - padL) / plotW) * 70);
    let pct = Math.round((1 - (y - padT) / plotH) * 100);
    temp = Math.max(30, Math.min(100, temp));
    pct = Math.max(0, Math.min(100, pct));

    if (draggingIdx > 0) temp = Math.max(temp, points[draggingIdx - 1].temp + 2);
    if (draggingIdx < points.length - 1) temp = Math.min(temp, points[draggingIdx + 1].temp - 2);

    const next = points.map((pt, i) => (i === draggingIdx ? { temp, pct } : pt));
    onChange(next);
  };

  const targetPct = interpolateCurve(testTemp, points);
  const cpuPwmByte = targetPct <= 0 ? 0 : Math.min(144, Math.max(35, Math.round(35 + (144 - 35) * (targetPct / 100))));

  const polyPoints = points.map((pt) => `${toX(pt.temp)},${toY(pt.pct)}`).join(' ');
  const areaPoints = `${toX(points[0].temp)},${toY(0)} ${polyPoints} ${toX(points[points.length - 1].temp)},${toY(0)}`;

  return (
    <div className="space-y-4">
      <div className="border border-slate-200 dark:border-slate-800 rounded-lg bg-slate-50 dark:bg-slate-950/60 p-4">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-56 select-none touch-none"
          onPointerMove={handlePointerMove}
          onPointerUp={() => setDraggingIdx(null)}
          onPointerLeave={() => setDraggingIdx(null)}
        >
          {[0, 25, 50, 75, 100].map((p) => (
            <g key={p}>
              <line
                x1={padL}
                y1={toY(p)}
                x2={width - padR}
                y2={toY(p)}
                stroke="currentColor"
                className="text-slate-200 dark:text-slate-800"
                strokeWidth={1}
              />
              <text
                x={8}
                y={toY(p) + 4}
                className="fill-slate-500 dark:fill-slate-400 text-[11px] font-mono"
              >
                {p}%
              </text>
            </g>
          ))}
          {[30, 45, 60, 75, 90, 100].map((t) => (
            <g key={t}>
              <line
                x1={toX(t)}
                y1={padT}
                x2={toX(t)}
                y2={height - padB}
                stroke="currentColor"
                className="text-slate-200 dark:text-slate-800"
                strokeWidth={1}
              />
              <text
                x={toX(t) - 12}
                y={height - 8}
                className="fill-slate-500 dark:fill-slate-400 text-[11px] font-mono"
              >
                {t}°C
              </text>
            </g>
          ))}

          <polygon points={areaPoints} fill="rgba(2, 132, 199, 0.12)" />
          <polyline
            fill="none"
            stroke="#0284C7"
            strokeWidth={2.5}
            points={polyPoints}
          />

          {/* Live test probe marker */}
          <line
            x1={toX(testTemp)}
            y1={padT}
            x2={toX(testTemp)}
            y2={height - padB}
            stroke="#D97706"
            strokeWidth={1.5}
            strokeDasharray="4 4"
          />
          <circle cx={toX(testTemp)} cy={toY(targetPct)} r={5} fill="#D97706" />

          {points.map((pt, idx) => (
            <g
              key={idx}
              className="cursor-grab active:cursor-grabbing"
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId);
                setDraggingIdx(idx);
              }}
            >
              <circle cx={toX(pt.temp)} cy={toY(pt.pct)} r={10} fill="transparent" />
              <circle cx={toX(pt.temp)} cy={toY(pt.pct)} r={6} fill="#0284C7" />
              <circle cx={toX(pt.temp)} cy={toY(pt.pct)} r={2.5} fill="#FFFFFF" />
            </g>
          ))}
        </svg>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-center text-sm">
        <div className="md:col-span-2 flex items-center gap-4">
          <label htmlFor="curve-temp-probe" className="text-slate-600 dark:text-slate-300 whitespace-nowrap">
            Sensor Test Temp
          </label>
          <input
            id="curve-temp-probe"
            type="range"
            min={30}
            max={100}
            value={testTemp}
            onChange={(e) => onTestTempChange(Number(e.target.value))}
            className="w-full accent-sky-600"
          />
          <span className="font-mono tabular-nums text-slate-900 dark:text-slate-100 w-12 text-right">
            {testTemp}°C
          </span>
        </div>
        <div className="flex items-center justify-end gap-3 font-mono tabular-nums text-xs text-slate-600 dark:text-slate-400">
          <span>Duty {targetPct}%</span>
          <span aria-hidden="true">/</span>
          <span>EC 0x4C={cpuPwmByte}/144</span>
          <span aria-hidden="true">/</span>
          <span>Hyst {hysteresisC}°C</span>
        </div>
      </div>
    </div>
  );
};
