/**
 * EnergyIntelPanel — WFEI Weather-Fundamental Energy Intelligence
 *
 * Shows:
 *  - Fundamental price vs market price (NordPool FI)
 *  - Speculation index gauge (overvalued / undervalued)
 *  - Clean Energy Index (0-1 donut)
 *  - Energy mix breakdown (solar/wind/hydro/nuclear/fossil)
 *  - DRES action recommendation
 *  - Model training status
 */

import { useMemo } from 'react'

// ── colour helpers ────────────────────────────────────────────────────────────
const SPEC_COLOR = (v) => {
  if (v > 0.40) return '#ef4444'  // red   — heavily overvalued
  if (v > 0.20) return '#f97316'  // orange
  if (v > 0.05) return '#facc15'  // yellow
  if (v < -0.20) return '#22c55e' // green  — undervalued / cheap
  return '#60a5fa'                 // blue   — neutral
}

const MIX_COLORS = {
  solar:   '#facc15',
  wind:    '#60a5fa',
  hydro:   '#34d399',
  nuclear: '#a78bfa',
  fossil:  '#f87171',
}

const MIX_LABELS = {
  solar:   'Solar ☀️',
  wind:    'Wind 🌬️',
  hydro:   'Hydro 💧',
  nuclear: 'Nuclear ⚛️',
  fossil:  'Fossil 🔥',
}

const ACTION_META = {
  avoid_grid_buy:        { color: '#ef4444', icon: '🚫', label: 'Avoid grid purchase' },
  max_storage_charge:    { color: '#22c55e', icon: '⚡', label: 'Max storage charge' },
  opportunistic_grid_buy:{ color: '#34d399', icon: '💰', label: 'Buy cheap now' },
  defer_to_hydro_window: { color: '#60a5fa', icon: '💧', label: 'Await hydro window' },
  conservation_mode:     { color: '#f97316', icon: '🔋', label: 'Conservation mode' },
  solar_priority:        { color: '#facc15', icon: '☀️', label: 'Solar priority' },
  normal_operation:      { color: '#94a3b8', icon: '✅', label: 'Normal operation' },
}

// ── subcomponents ─────────────────────────────────────────────────────────────

function SpeculationGauge({ value }) {
  // value: -1 .. +2 → render as horizontal bar centered at 0
  const clamp = Math.max(-1, Math.min(1, value))
  const pct   = ((clamp + 1) / 2) * 100  // 0 → left, 50 → center (0), 100 → right
  const color = SPEC_COLOR(value)
  const pctStr = `${value >= 0 ? '+' : ''}${(value * 100).toFixed(1)}%`

  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-slate-400">
        <span>undervalued</span>
        <span className="font-bold" style={{ color }}>{pctStr}</span>
        <span>overvalued</span>
      </div>
      <div className="relative h-3 rounded-full bg-slate-700 overflow-hidden">
        {/* center tick */}
        <div className="absolute left-1/2 top-0 w-px h-full bg-slate-500 opacity-60" />
        {/* indicator */}
        <div
          className="absolute top-0 h-full w-2 rounded-full transition-all duration-700"
          style={{
            left: `calc(${pct}% - 4px)`,
            backgroundColor: color,
            boxShadow: `0 0 8px ${color}`,
          }}
        />
      </div>
    </div>
  )
}

function MiniDonut({ value, size = 56, color = '#60a5fa', label }) {
  // Simple CSS-based donut showing a 0-1 value
  const deg = Math.round(value * 360)
  return (
    <div className="flex flex-col items-center gap-1">
      <div
        className="rounded-full flex items-center justify-center"
        style={{
          width:  size,
          height: size,
          background: `conic-gradient(${color} ${deg}deg, #1e293b ${deg}deg)`,
        }}
      >
        <div
          className="rounded-full bg-slate-900 flex items-center justify-center text-xs font-bold"
          style={{ width: size * 0.65, height: size * 0.65, color }}
        >
          {Math.round(value * 100)}%
        </div>
      </div>
      {label && <span className="text-xs text-slate-400">{label}</span>}
    </div>
  )
}

function EnergyMixBar({ mix }) {
  if (!mix) return null
  const keys = ['nuclear', 'hydro', 'wind', 'solar', 'fossil']
  return (
    <div className="flex flex-col gap-1">
      <div className="flex h-5 rounded-full overflow-hidden">
        {keys.map(k => {
          const pct = ((mix[k] || 0) * 100).toFixed(1)
          if (pct < 0.5) return null
          return (
            <div
              key={k}
              style={{ width: `${pct}%`, backgroundColor: MIX_COLORS[k] }}
              title={`${MIX_LABELS[k]}: ${pct}%`}
            />
          )
        })}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        {keys.map(k => {
          const pct = ((mix[k] || 0) * 100).toFixed(0)
          if (pct < 1) return null
          return (
            <span key={k} className="text-xs flex items-center gap-1">
              <span
                className="inline-block w-2 h-2 rounded-sm"
                style={{ backgroundColor: MIX_COLORS[k] }}
              />
              <span style={{ color: MIX_COLORS[k] }}>{MIX_LABELS[k].split(' ')[0]}</span>
              <span className="text-slate-400">{pct}%</span>
            </span>
          )
        })}
      </div>
    </div>
  )
}

// ── Merit Order Diagnostics ───────────────────────────────────────────────────

function MeritOrderDiag({ mix, marketPrice }) {
  if (!mix || marketPrice == null) return null

  const cheapShare   = (mix.nuclear || 0) + (mix.hydro || 0) + (mix.wind || 0)
  const cheapPct     = (cheapShare * 100).toFixed(0)
  const solarPct     = ((mix.solar  || 0) * 100).toFixed(0)
  const fossilPct    = ((mix.fossil || 0) * 100).toFixed(0)
  // How much revenue per MWh do cheap units earn thanks to marginal pricing
  const meritPremium = (cheapShare * marketPrice).toFixed(0)

  let label, color, icon, desc
  if (marketPrice < 50) {
    label = 'Cheap market conditions'
    color = '#22c55e'
    icon  = '💚'
    desc  = 'Spot prices low — electricity cheap regardless of production mix.'
  } else if (cheapShare > 0.65) {
    label = 'Merit order effect'
    color = '#ef4444'
    icon  = '⚠️'
    desc  = `${cheapPct}% of production is near-zero marginal cost (nuclear + hydro + wind). The most expensive unit sets the price for all — including the cheap ones.`
  } else if (cheapShare > 0.45) {
    label = 'Mixed pricing'
    color = '#f97316'
    icon  = '📊'
    desc  = `${cheapPct}% cheap capacity — price is partly merit order effect, partly genuine capacity pressure.`
  } else {
    label = 'Capacity scarcity'
    color = '#60a5fa'
    icon  = '⚡'
    desc  = `Only ${cheapPct}% cheap production — high price reflects genuine scarcity, not merit order.`
  }

  return (
    <div className="bg-slate-900/60 rounded-xl p-3 flex flex-col gap-3">
      <span className="text-xs text-slate-400 uppercase tracking-wider font-bold">
        Merit Order Diagnostics
      </span>

      {/* Diagnosis badge */}
      <div
        className="flex items-center gap-2 rounded-lg px-3 py-2"
        style={{ backgroundColor: color + '18', border: `1px solid ${color}44` }}
      >
        <span className="text-base leading-none">{icon}</span>
        <span className="text-sm font-semibold" style={{ color }}>{label}</span>
      </div>
      <p className="text-xs text-slate-400 leading-relaxed">{desc}</p>

      {/* Key numbers */}
      <div className="grid grid-cols-3 gap-2">
        <div className="bg-slate-800/60 rounded-lg p-2 flex flex-col items-center">
          <span className="text-[9px] text-slate-500 uppercase tracking-wider">Cheap share</span>
          <span className="text-lg font-bold text-purple-300">{cheapPct}<span className="text-xs text-purple-500 ml-0.5">%</span></span>
          <span className="text-[9px] text-slate-600 text-center">nuclear+hydro+wind</span>
        </div>
        <div className="bg-slate-800/60 rounded-lg p-2 flex flex-col items-center">
          <span className="text-[9px] text-slate-500 uppercase tracking-wider">Merit premium</span>
          <span className="text-lg font-bold" style={{ color }}>{meritPremium}<span className="text-xs text-slate-500 ml-0.5">€/MWh</span></span>
          <span className="text-[9px] text-slate-600 text-center">cheap units' revenue</span>
        </div>
        <div className="bg-slate-800/60 rounded-lg p-2 flex flex-col items-center">
          <span className="text-[9px] text-slate-500 uppercase tracking-wider">Spot</span>
          <span className="text-lg font-bold text-white">{marketPrice.toFixed(0)}<span className="text-xs text-slate-500 ml-0.5">€/MWh</span></span>
          <span className="text-[9px] text-slate-600 text-center">NordPool FI</span>
        </div>
      </div>

      {/* Production mix stacked bar */}
      <div>
        <div className="flex h-2.5 rounded-full overflow-hidden bg-slate-700">
          <div style={{ width: `${cheapPct}%`,  backgroundColor: '#a78bfa' }} title={`Nuclear+Hydro+Wind ${cheapPct}%`} />
          <div style={{ width: `${solarPct}%`,  backgroundColor: '#facc15' }} title={`Solar ${solarPct}%`} />
          <div style={{ width: `${fossilPct}%`, backgroundColor: '#f87171' }} title={`Fossil ${fossilPct}%`} />
        </div>
        <div className="flex gap-3 mt-1 text-[9px] text-slate-500">
          <span><span className="text-purple-300">■</span> Nuclear+Hydro+Wind {cheapPct}%</span>
          <span><span className="text-yellow-300">■</span> Solar {solarPct}%</span>
          <span><span className="text-red-400">■</span> Fossil {fossilPct}%</span>
        </div>
      </div>
    </div>
  )
}

// ── main component ────────────────────────────────────────────────────────────

export default function EnergyIntelPanel({ intelligence }) {
  const d = intelligence

  const action = useMemo(() => {
    if (!d?.dres_action) return ACTION_META.normal_operation
    return ACTION_META[d.dres_action] || ACTION_META.normal_operation
  }, [d?.dres_action])

  const specIdx   = d?.speculation_index ?? 0
  const cleanIdx  = d?.clean_energy_index ?? 0
  const fundPrice = d?.fundamental_price
  const mktPrice  = d?.market_price

  if (!d) {
    return (
      <div className="rounded-2xl border border-slate-700/60 bg-slate-800/70 p-4 text-slate-400 text-sm flex items-center gap-2">
        <span className="animate-spin text-lg">⚙️</span>
        WFEI model starting — loading historical ENTSO-E prices…
      </div>
    )
  }

  return (
    <div className="rounded-2xl border border-slate-700/60 bg-slate-800/70 p-4 flex flex-col gap-4">

      {/* Header */}
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
          <span>⚡</span> Energy Intelligence
        </h2>
        <span className="text-xs text-slate-500">
          {d.source === 'live' ? '🟢 live ML' : d.source === 'prior_loaded' ? '🟡 saved model' : '🔵 prior model'}
          {d.n_training_samples > 0 ? ` · ${d.n_training_samples} samples` : ''}
        </span>
      </div>

      {/* Price comparison row */}
      <div className="grid grid-cols-2 gap-3">
        <div className="bg-slate-900/60 rounded-xl p-3 flex flex-col gap-1">
          <span className="text-xs text-slate-400">Market (NordPool FI)</span>
          <span className="text-2xl font-bold text-white">
            {mktPrice != null ? `${mktPrice.toFixed(1)}` : '–'}
            <span className="text-sm text-slate-400 ml-1">€/MWh</span>
          </span>
        </div>
        <div className="bg-slate-900/60 rounded-xl p-3 flex flex-col gap-1">
          <span className="text-xs text-slate-400">Fundamental value</span>
          <span className="text-2xl font-bold" style={{ color: '#a78bfa' }}>
            {fundPrice != null ? `${fundPrice.toFixed(1)}` : '–'}
            <span className="text-sm text-slate-400 ml-1">€/MWh</span>
          </span>
        </div>
      </div>

      {/* Speculation gauge */}
      <div className="bg-slate-900/60 rounded-xl p-3 flex flex-col gap-2">
        <span className="text-xs text-slate-400">Speculation Index</span>
        <SpeculationGauge value={specIdx} />
        <p className="text-xs text-slate-500 leading-relaxed">
          {specIdx > 0.40
            ? '⚠️ Market price significantly above fundamental — correction likely'
            : specIdx > 0.20
              ? '📈 Market carries a premium over renewable supply fundamentals'
              : specIdx < -0.20
                ? '💡 Market price below fundamental — good time to buy / charge'
                : '✅ Price aligned with weather and capacity fundamentals'}
        </p>
      </div>

      {/* CEI + mix row */}
      <div className="grid grid-cols-3 gap-3 items-start">
        <div className="flex flex-col items-center gap-2">
          <MiniDonut value={cleanIdx} color="#34d399" label="Clean CEI" />
        </div>
        <div className="col-span-2 bg-slate-900/60 rounded-xl p-3 flex flex-col gap-2">
          <span className="text-xs text-slate-400">Est. source mix today</span>
          <EnergyMixBar mix={d.energy_mix} />
        </div>
      </div>

      {/* Merit Order diagnostics */}
      <MeritOrderDiag mix={d.energy_mix} marketPrice={mktPrice} />

      {/* Live sensor readings */}
      <div className="grid grid-cols-3 gap-2">
        {[
          { label: 'GHI', value: `${(d.solar_ghi ?? 0).toFixed(0)} W/m²`, color: '#facc15' },
          { label: 'Wind', value: `${(d.wind_ms ?? 0).toFixed(1)} m/s`, color: '#60a5fa' },
          { label: 'Temp', value: `${(d.temperature ?? 0).toFixed(1)} °C`, color: '#fb923c' },
        ].map(({ label, value, color }) => (
          <div key={label} className="bg-slate-900/60 rounded-lg p-2 flex flex-col items-center">
            <span className="text-xs text-slate-500">{label}</span>
            <span className="text-sm font-semibold" style={{ color }}>{value}</span>
          </div>
        ))}
      </div>

      {/* DRES action */}
      <div
        className="rounded-xl p-3 flex flex-col gap-2 border"
        style={{
          borderColor: action.color + '55',
          backgroundColor: action.color + '11',
        }}
      >
        <div className="flex items-center gap-2">
          <span className="text-xl">{action.icon}</span>
          <span className="text-sm font-semibold" style={{ color: action.color }}>
            {action.label}
          </span>
        </div>
        {d.dres_reason && (
          <p className="text-xs text-slate-400 leading-relaxed">{d.dres_reason}</p>
        )}
      </div>

    </div>
  )
}
