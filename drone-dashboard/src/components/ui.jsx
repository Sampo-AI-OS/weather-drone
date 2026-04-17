/** Small reusable primitives used throughout the dashboard. */
import { Wifi, WifiOff } from 'lucide-react'

export function ConnectionBadge({ connected, lastPing }) {
  return (
    <span className={`pill ${connected ? 'bg-accent-green/20 text-accent-green' : 'bg-accent-red/20 text-accent-red'}`}>
      {connected ? <Wifi size={11} /> : <WifiOff size={11} />}
      {connected ? 'LIVE' : 'OFFLINE'}
      {lastPing && <span className="text-slate-400 ml-1">{lastPing.toLocaleTimeString()}</span>}
    </span>
  )
}

export function Metric({ label, value, unit, color = 'text-accent-cyan' }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-slate-500 uppercase tracking-wider">{label}</span>
      <span className={`text-2xl font-bold ${color}`}>
        {value ?? <span className="text-slate-600 text-base">—</span>}
        {value != null && unit && <span className="text-sm text-slate-400 ml-1">{unit}</span>}
      </span>
    </div>
  )
}

export function SectionTitle({ children }) {
  return (
    <h2 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-500 mb-3">
      {children}
    </h2>
  )
}
