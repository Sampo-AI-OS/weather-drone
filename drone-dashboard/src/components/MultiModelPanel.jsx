/**
 * MultiModelPanel — NWP ensemble spread visualisation.
 *
 * Shows the 4 NWP models (ECMWF IFS / NOAA GFS / DWD ICON / CAN GEM)
 * for the primary Helsinki-Alpha node, their temperature spread, and the
 * IDW multi-node network consensus.
 *
 * Academic relevance:
 *   - Ensemble spread σ is a recognised proxy for forecast uncertainty
 *     (Palmer 2019; Leutbecher & Palmer 2008).
 *   - Inter-model σ for all 20 independent obs (5 nodes × 4 models) feeds
 *     the confidence formula: conf = 0.6 + 0.07N − penalty(σ).
 *   - Bias-corrected consensus uses EWMA-corrected per-model offsets from
 *     FMI Kaisaniemi ground-truth observations.
 */
import { SectionTitle } from './ui'
import {
  BarChart, Bar, Cell, XAxis, YAxis, ReferenceLine, CartesianGrid,
  ResponsiveContainer, Tooltip,
} from 'recharts'
import { Activity } from 'lucide-react'

const MODEL_COLORS = {
  'ECMWF IFS': '#06b6d4',
  'NOAA GFS':  '#34d399',
  'DWD ICON':  '#f59e0b',
  'CAN GEM':   '#818cf8',
}

const NODE_COLORS = {
  1: '#06b6d4',  // HEL-α cyan
  2: '#818cf8',  // SVL-β violet
  3: '#34d399',  // REY-γ emerald
  4: '#fb923c',  // MSK-δ orange
  5: '#f472b6',  // BRG-ε pink
}

function ModelTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 6, padding: '6px 10px', fontSize: 10,
    }}>
      <p style={{ color: '#94a3b8', marginBottom: 2 }}>{label}</p>
      {payload.map(p => (
        <p key={p.dataKey} style={{ color: p.fill ?? p.color, margin: '1px 0' }}>
          {p.name ?? p.dataKey}: <b>{p.value?.toFixed(2) ?? '—'}</b> °C
        </p>
      ))}
    </div>
  )
}

export function MultiModelPanel({ fleet }) {
  const drones    = fleet?.drones ?? []
  const consensus = fleet?.fleet_summary?.network_consensus ?? null
  const summary   = fleet?.fleet_summary ?? null

  // Primary node = Helsinki-Alpha (id=1)
  const helDrone = drones.find(d => d.id === 1) ?? drones[0]
  const models   = helDrone?.models ?? {}

  // Build per-model bar data for HEL-α
  const modelBarData = Object.entries(models)
    .filter(([, m]) => m.temp_c != null)
    .map(([id, m]) => ({
      name:  m.label,
      temp:  +(m.temp_c.toFixed(2)),
      wind:  m.wind_ms != null ? +(m.wind_ms.toFixed(1)) : null,
    }))

  // Build per-node temperature comparison
  const nodeBarData = drones
    .filter(d => d.nwp?.temp_c != null)
    .map(d => ({
      name:   d.callsign,
      temp:   +(d.nwp.temp_c.toFixed(2)),
      spread: d.nwp.model_spread_c ?? 0,
      color:  NODE_COLORS[d.id] ?? '#64748b',
    }))

  const consensusTemp = consensus?.temp_c
  const uncertainty   = consensus?.temp_uncertainty_c
  const confPct       = consensus?.confidence != null
    ? (consensus.confidence * 100).toFixed(0) : null
  const totalObs      = consensus?.total_observations ?? null
  const biasCorr      = consensus?.bias_corrected ?? false
  const modelsUsed    = consensus?.models_used ?? []

  if (!fleet || drones.length === 0) {
    return (
      <div className="panel-live flex flex-col gap-2">
        <SectionTitle>NWP Ensemble · Multi-Model</SectionTitle>
        <p className="text-xs text-slate-500">Awaiting fleet telemetry…</p>
      </div>
    )
  }

  return (
    <div className="panel-live flex flex-col gap-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <SectionTitle>NWP Ensemble · Multi-Model</SectionTitle>
        {confPct && (
          <span className="flex items-center gap-1 text-[10px]">
            <Activity size={10} className="text-emerald-400" />
            <span className="text-emerald-400">{confPct}%</span>
            <span className="text-slate-500 ml-1">{totalObs} obs</span>
          </span>
        )}
      </div>

      {/* IDW Consensus summary */}
      {consensus && (
        <div className="grid grid-cols-3 gap-2 text-xs">
          <div>
            <p className="text-[10px] text-slate-500 uppercase">IDW Consensus</p>
            <p className="font-mono font-bold text-base text-cyan-300">
              {consensusTemp?.toFixed(2) ?? '—'} °C
            </p>
            {uncertainty != null && (
              <p className="text-[10px] text-slate-500">
                ±{uncertainty.toFixed(2)} °C σ
              </p>
            )}
          </div>
          <div>
            <p className="text-[10px] text-slate-500 uppercase">Wind</p>
            <p className="font-mono font-bold text-base text-teal-300">
              {consensus.wind_ms?.toFixed(1) ?? '—'} m/s
            </p>
            {consensus.wind_uncertainty_ms != null && (
              <p className="text-[10px] text-slate-500">
                ±{consensus.wind_uncertainty_ms.toFixed(2)} σ
              </p>
            )}
          </div>
          <div>
            <p className="text-[10px] text-slate-500 uppercase">Cloud</p>
            <p className="font-mono font-bold text-base text-slate-300">
              {consensus.cloud_pct != null ? `${Math.round(consensus.cloud_pct)}%` : '—'}
            </p>
            <p className={`text-[10px] ${biasCorr ? 'text-violet-400' : 'text-slate-600'}`}>
              {biasCorr ? 'FMI bias corrected' : 'uncorrected'}
            </p>
          </div>
        </div>
      )}

      {/* HEL-α: 4-model temperature bar chart */}
      {modelBarData.length > 0 && (
        <div className="h-24">
          <p className="text-[10px] text-slate-500 mb-1 uppercase tracking-wider">
            HEL-α model spread (4 NWP) — temperature °C
          </p>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={modelBarData} margin={{ top: 2, right: 4, bottom: 0, left: -22 }}>
              <CartesianGrid strokeDasharray="2 4" stroke="#1e293b" vertical={false} />
              <XAxis dataKey="name" tick={{ fill: '#64748b', fontSize: 8 }} tickLine={false} />
              <YAxis
                domain={['auto', 'auto']}
                tick={{ fill: '#64748b', fontSize: 8 }}
                tickLine={false}
              />
              {consensusTemp != null && (
                <ReferenceLine
                  y={consensusTemp}
                  stroke="#a5f3fc"
                  strokeDasharray="3 3"
                  label={{ value: 'IDW', fill: '#a5f3fc', fontSize: 8, position: 'right' }}
                />
              )}
              <Tooltip content={<ModelTooltip />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
              <Bar dataKey="temp" radius={[3, 3, 0, 0]}>
                {modelBarData.map(d => (
                  <Cell key={d.name} fill={MODEL_COLORS[d.name] ?? '#475569'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* 5-node temperature network vs IDW */}
      {nodeBarData.length > 1 && (
        <div className="h-20">
          <p className="text-[10px] text-slate-500 mb-1 uppercase tracking-wider">
            Network nodes — NWP temp °C (bar = model spread σ)
          </p>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={nodeBarData} margin={{ top: 2, right: 4, bottom: 0, left: -22 }}>
              <XAxis dataKey="name" tick={{ fill: '#64748b', fontSize: 8 }} tickLine={false} />
              <YAxis domain={['auto', 'auto']} tick={{ fill: '#64748b', fontSize: 8 }} tickLine={false} />
              {consensusTemp != null && (
                <ReferenceLine y={consensusTemp} stroke="#a5f3fc" strokeDasharray="3 3" />
              )}
              <Tooltip content={<ModelTooltip />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
              <Bar dataKey="temp" radius={[3, 3, 0, 0]}>
                {nodeBarData.map(d => (
                  <Cell key={d.name} fill={d.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Model tags */}
      {modelsUsed.length > 0 && (
        <div className="flex flex-wrap gap-1.5 border-t border-brand-600 pt-2">
          {modelsUsed.map(m => (
            <span
              key={m}
              className="text-[10px] px-1.5 py-0.5 rounded border"
              style={{
                color: MODEL_COLORS[m] ?? '#94a3b8',
                borderColor: (MODEL_COLORS[m] ?? '#475569') + '55',
                background: (MODEL_COLORS[m] ?? '#475569') + '15',
              }}
            >
              {m}
            </span>
          ))}
          <span className="text-[10px] text-slate-600 ml-auto">
            {drones.length} nodes · IDW fusion
          </span>
        </div>
      )}
    </div>
  )
}
