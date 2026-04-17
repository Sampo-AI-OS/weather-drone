import { Metric, SectionTitle } from './ui'
import { ShieldAlert, ShieldCheck } from 'lucide-react'

function riskColor(level) {
  if (!level) return 'text-slate-400'
  const l = level.toLowerCase()
  if (l === 'high' || l === 'very_high') return 'text-accent-red'
  if (l === 'medium' || l === 'moderate') return 'text-accent-amber'
  return 'text-accent-green'
}

export function FloodPanel({ data }) {
  const flood = data?.flood ?? {}
  const risk = flood.flood_risk_level ?? flood.risk_level ?? null
  const discharge = flood.peak_discharge_m3s ?? flood.discharge_m3s ?? null
  const prob = flood.flood_probability_7day != null
    ? (flood.flood_probability_7day * 100).toFixed(0)
    : flood.probability_7day != null
      ? (flood.probability_7day * 100).toFixed(0)
      : null

  const isHigh = risk && (risk.toLowerCase() === 'high' || risk.toLowerCase() === 'very_high')

  return (
    <div className={isHigh ? 'panel-danger' : 'panel-live'}>
      <SectionTitle>GloFAS Flood Risk</SectionTitle>

      <div className="flex items-center gap-3 mb-3">
        {isHigh
          ? <ShieldAlert size={20} className="text-accent-red flex-shrink-0" />
          : <ShieldCheck size={20} className="text-accent-green flex-shrink-0" />
        }
        <span className={`text-lg font-bold ${riskColor(risk)}`}>
          {risk ? risk.replace('_', ' ').toUpperCase() : 'NO DATA'}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Metric label="Discharge" value={discharge != null ? discharge.toFixed(1) : null} unit="m³/s" color="text-blue-400" />
        <Metric label="7-day prob" value={prob} unit="%" color={isHigh ? 'text-accent-red' : 'text-accent-green'} />
      </div>

      {flood.source && (
        <p className="text-xs text-slate-500 mt-3">
          Source: {flood.source} · Helsinki 60.17°N
        </p>
      )}
    </div>
  )
}
