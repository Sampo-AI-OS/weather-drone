import { SectionTitle } from './ui'
import { AlertTriangle, Info } from 'lucide-react'

function severityColor(s) {
  if (!s) return 'text-slate-400 border-slate-600'
  if (s >= 4) return 'text-accent-red border-accent-red/40'
  if (s >= 3) return 'text-accent-amber border-accent-amber/40'
  return 'text-accent-cyan border-accent-cyan/30'
}

export function AnomalyPanel({ anomalies }) {
  const empty = !anomalies || anomalies.length === 0

  return (
    <div className={`${empty ? 'panel-live' : 'panel-warn'} flex flex-col gap-2`}>
      <SectionTitle>Anomaly Log</SectionTitle>

      {empty ? (
        <div className="flex items-center gap-2 text-slate-500 text-sm">
          <Info size={14} />
          No anomalies detected
        </div>
      ) : (
        <div className="flex flex-col gap-1.5 max-h-48 overflow-y-auto pr-1">
          {anomalies.map((a, i) => (
            <div
              key={a._ts ?? i}
              className={`flex items-start gap-2 border rounded-lg px-2 py-1.5 text-xs ${severityColor(a.severity)}`}
              style={{ background: 'rgba(0,0,0,0.2)' }}
            >
              <AlertTriangle size={12} className="mt-0.5 flex-shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="font-medium truncate">{a.anomaly_type ?? a.type ?? 'Unknown anomaly'}</p>
                {a.description && <p className="text-slate-400 truncate">{a.description}</p>}
                <p className="text-slate-500 mt-0.5">
                  drone {a.drone_id ?? '?'} · sev {a.severity ?? '?'}
                </p>
              </div>
              <span className="text-slate-600 flex-shrink-0 mt-0.5">
                {a.timestamp ? new Date(a.timestamp).toLocaleTimeString() : ''}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
