/**
 * SolarCalibrationPanel — visualises the Fingrid GHI-bin adaptive learning.
 *
 * Data source: drone:solar:fingrid Redis key (FingridSolarCalibrator)
 * Academic context:
 *   - Each GHI irradiance bin maintains an independent EWMA calibration
 *     factor k, which converges from 1.0 toward the true ratio of
 *     measured / theoretical production.  Temperature derating (−0.4%/°C)
 *     is applied before the ratio is computed, so k → 1 in an ideal model.
 *   - This implements a non-parametric piecewise-linear bias correction over
 *     the irradiance axis, updated online (O(1) per sample, no retraining).
 */
import { SectionTitle } from './ui'
import {
  BarChart, Bar, Cell,
  XAxis, YAxis, Tooltip, ReferenceLine,
  ResponsiveContainer, CartesianGrid,
} from 'recharts'
import { TrendingUp, TrendingDown, Minus, Zap } from 'lucide-react'

const BIN_COLORS = {
  dawn:   '#475569',
  low:    '#7dd3fc',
  medium: '#38bdf8',
  high:   '#f59e0b',
  peak:   '#fbbf24',
}

const BIN_RANGES = {
  dawn:   '20–100',
  low:    '100–250',
  medium: '250–450',
  high:   '450–650',
  peak:   '650+',
}

function KTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  const k = payload[0]?.value
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 6, padding: '6px 10px', fontSize: 10,
    }}>
      <p style={{ color: '#94a3b8' }}>{label} · {BIN_RANGES[label]} W/m²</p>
      <p style={{ color: payload[0]?.fill, margin: '2px 0' }}>
        k = <b>{k?.toFixed(4)}</b>
      </p>
      <p style={{ color: '#64748b', fontSize: 9, marginTop: 2 }}>
        {k > 1.01 ? 'NWP underestimates GHI'
          : k < 0.99 ? 'NWP overestimates GHI'
          : 'Model well-calibrated'}
      </p>
    </div>
  )
}

function TrendIcon({ v }) {
  if (v == null) return <Minus size={11} className="text-slate-500" />
  if (v >  0.01) return <TrendingUp  size={11} className="text-orange-400" />
  if (v < -0.01) return <TrendingDown size={11} className="text-sky-400" />
  return <Minus size={11} className="text-slate-400" />
}

export function SolarCalibrationPanel({ solar }) {
  const byBin = solar?.calibration_by_bin ?? null
  const k      = solar?.calibration_factor ?? null
  const n      = solar?.n_samples          ?? 0
  const conf   = solar?.confidence         != null ? (solar.confidence * 100).toFixed(0) : null
  const trend  = solar?.trend              ?? null
  const actMW  = solar?.actual_mw          ?? null
  const ghiNow = solar?.ghi_wm2            ?? null
  const capMW  = solar?.finland_capacity_mw ?? 450

  const barData = byBin
    ? Object.entries(byBin).map(([bin, val]) => ({ bin, k: +(val.toFixed(4)) }))
    : []

  // Theoretical MW at current GHI with current k
  const theorMW = (ghiNow != null && k != null)
    ? (capMW * ghiNow / 1000 * k).toFixed(1)
    : null

  if (!solar) {
    return (
      <div className="panel-live flex flex-col gap-2">
        <SectionTitle>Fingrid Solar Calibration</SectionTitle>
        <p className="text-xs text-slate-500">
          Awaiting Fingrid dataset-247 — calibrator starts on first GHI &gt; 20 W/m²…
        </p>
      </div>
    )
  }

  return (
    <div className="panel-live flex flex-col gap-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <SectionTitle>Fingrid Solar Calibration</SectionTitle>
        <span className="flex items-center gap-1 text-[10px]">
          <Zap size={10} className="text-amber-400" />
          <span className="text-slate-400">{n} samples</span>
          {conf && (
            <span className="ml-2 px-1.5 py-0.5 rounded bg-amber-900/40 text-amber-300 border border-amber-700/30">
              {conf}% conf
            </span>
          )}
        </span>
      </div>

      {/* Global EWMA + live values */}
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div className="flex flex-col gap-0.5">
          <span className="text-[10px] text-slate-500 uppercase">Global k</span>
          <span className={`font-mono font-bold text-base ${
            k == null ? 'text-slate-500'
            : k > 1.02 ? 'text-orange-400'
            : k < 0.97 ? 'text-sky-400'
            : 'text-emerald-400'
          }`}>{k?.toFixed(4) ?? '—'}</span>
          <span className="flex items-center gap-1 text-slate-500 text-[10px]">
            <TrendIcon v={trend} /> {trend != null ? (trend > 0 ? '+' : '') + trend.toFixed(4) : ''}
          </span>
        </div>
        <div className="flex flex-col gap-0.5">
          <span className="text-[10px] text-slate-500 uppercase">Fingrid MW</span>
          <span className="font-mono font-bold text-base text-amber-300">
            {actMW != null ? actMW.toFixed(1) : '—'}
          </span>
          <span className="text-[10px] text-slate-500">actual</span>
        </div>
        <div className="flex flex-col gap-0.5">
          <span className="text-[10px] text-slate-500 uppercase">GHI → MW</span>
          <span className="font-mono font-bold text-base text-yellow-300">
            {theorMW ?? '—'}
          </span>
          <span className="text-[10px] text-slate-500">calibrated</span>
        </div>
      </div>

      {/* Per-bin k bar chart */}
      {barData.length > 0 && (
        <div className="h-28">
          <p className="text-[10px] text-slate-500 mb-1 uppercase tracking-wider">
            Calibration factor k by GHI irradiance bin
          </p>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={barData} margin={{ top: 2, right: 4, bottom: 0, left: -24 }}>
              <CartesianGrid strokeDasharray="2 4" stroke="#1e293b" vertical={false} />
              <XAxis
                dataKey="bin"
                tick={{ fill: '#64748b', fontSize: 9 }}
                tickLine={false}
              />
              <YAxis
                domain={[0.7, 1.3]}
                tick={{ fill: '#64748b', fontSize: 9 }}
                tickLine={false}
              />
              <ReferenceLine y={1.0} stroke="#4ade80" strokeDasharray="3 3"
                label={{ value: 'k=1', fill: '#4ade80', fontSize: 8, position: 'right' }} />
              <Tooltip content={<KTooltip />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
              <Bar dataKey="k" radius={[3, 3, 0, 0]}>
                {barData.map(d => (
                  <Cell key={d.bin} fill={BIN_COLORS[d.bin] ?? '#475569'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Interpretation */}
      <div className="border-t border-brand-600 pt-2 text-[10px] text-slate-500 space-y-0.5">
        <p>
          <span className="text-slate-300">k &lt; 1</span> → Open-Meteo overestimates GHI ·{' '}
          <span className="text-slate-300">k &gt; 1</span> → underestimates
        </p>
        <p>
          Source: Fingrid dataset-247 (Finland solar, CC 4.0 BY) ·{' '}
          capacity {capMW} MW · temp coeff −0.4 %/°C
        </p>
        {ghiNow != null && (
          <p>Current GHI <span className="text-yellow-300">{Math.round(ghiNow)} W/m²</span></p>
        )}
      </div>
    </div>
  )
}
