import { Metric, SectionTitle } from './ui'
import { Activity } from 'lucide-react'

export function BiasPanel({ data }) {
  const bias = data?.bias_stats ?? {}
  const method = bias.method ?? null
  const conf = bias.confidence != null ? (bias.confidence * 100).toFixed(0) : null
  const ewma = bias.temperature_bias_c != null ? bias.temperature_bias_c.toFixed(2) : null
  const std = bias.temp_std_c != null ? bias.temp_std_c.toFixed(2) : null
  const trend = bias.bias_trend_c_per_h != null ? bias.bias_trend_c_per_h.toFixed(3) : null
  const n = bias.n_samples ?? 0

  if (!method || method === 'unavailable') {
    return (
      <div className="panel-live flex flex-col gap-2">
        <SectionTitle>FMI Adaptive Bias</SectionTitle>
        <p className="text-xs text-slate-500">Bias tracker initialising — awaiting observations…</p>
      </div>
    )
  }

  return (
    <div className="panel-live flex flex-col gap-3">
      <SectionTitle>FMI Adaptive Bias</SectionTitle>

      <div className="flex items-center gap-2 text-xs text-slate-400">
        <Activity size={12} />
        <span>{method}</span>
        <span className="ml-auto text-slate-500">{n} samples</span>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Metric label="EWMA Bias" value={ewma} unit="°C" color={ewma && parseFloat(ewma) > 0 ? 'text-orange-400' : 'text-sky-400'} />
        <Metric label="Confidence" value={conf} unit="%" color="text-accent-violet" />
        <Metric label="Std Dev" value={std} unit="°C" color="text-slate-400" />
        <Metric label="Trend" value={trend} unit="°C/h" color="text-slate-400" />
      </div>

      {/* Rolling confidence bar */}
      <div className="mt-1">
        <div className="h-1.5 rounded-full bg-brand-600 overflow-hidden">
          <div
            className="h-full rounded-full bg-accent-violet transition-all duration-700"
            style={{ width: `${conf ?? 0}%` }}
          />
        </div>
      </div>
    </div>
  )
}
