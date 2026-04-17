import { SectionTitle } from './ui'
import { Zap, Target, Droplets, Sun, Clock, AlertTriangle } from 'lucide-react'

const ACTION_META = {
  charge_now:    { color: 'text-accent-amber',  bg: 'bg-amber-900/40 border-amber-700/50',  icon: Zap,          label: 'CHARGE NOW' },
  use_hydro:     { color: 'text-accent-cyan',   bg: 'bg-cyan-900/40  border-cyan-700/50',   icon: Droplets,     label: 'USE HYDRO' },
  defer_charge:  { color: 'text-violet-400',    bg: 'bg-violet-900/40 border-violet-700/50', icon: Clock,        label: 'DEFER CHARGE' },
  sell_surplus:  { color: 'text-accent-green',  bg: 'bg-emerald-900/40 border-emerald-700/50', icon: Sun,        label: 'SELL SURPLUS' },
}

export function CoordinationPanel({ data }) {
  const status  = data?.status ?? null
  const conf    = data?.confidence_combined != null ? (data.confidence_combined * 100).toFixed(0) : null
  const action  = data?.dres_action ?? null
  const sees    = data?.drone_sees ?? null
  const reason  = data?.dres_action_reason ?? null
  const coordId = data?.coordination_id
  const hydro   = data?.hydro_opportunity ?? false

  const meta        = ACTION_META[action] ?? null
  const ActionIcon  = meta?.icon ?? Target
  const statusColor = status === 'coordinated' ? 'text-accent-green' : 'text-slate-500'

  return (
    <div className="panel-live flex flex-col gap-3">
      <SectionTitle>DRES Coordination</SectionTitle>

      {/* Status + confidence */}
      <div className="flex items-center gap-2">
        <Target size={14} className={statusColor} />
        <span className={`font-bold text-xs tracking-widest ${statusColor}`}>
          {status?.toUpperCase() ?? '—'}
        </span>
        {conf && (
          <span className="ml-auto pill bg-brand-600 text-slate-300 text-xs">
            {conf}% conf
          </span>
        )}
      </div>

      {/* DRES action badge */}
      {action ? (
        <div className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-bold ${meta?.bg ?? 'bg-brand-600 border-brand-400'}`}>
          <ActionIcon size={13} className={meta?.color ?? 'text-slate-400'} />
          <span className={meta?.color ?? 'text-slate-300'}>{meta?.label ?? action.toUpperCase()}</span>
          {hydro && <span className="ml-auto pill bg-cyan-900/60 text-cyan-300 border border-cyan-700/40 text-[10px]">HYDRO</span>}
        </div>
      ) : (
        <div className="text-xs text-slate-600 italic">Awaiting first cycle…</div>
      )}

      {/* Drone sensor reading */}
      {sees && (
        <div className="text-xs font-mono">
          <span className="text-slate-500">Sensor  </span>
          <span className="text-slate-300">{sees}</span>
        </div>
      )}

      {/* Decision reason */}
      {reason && (
        <div className="text-xs text-slate-500 italic border-l-2 border-brand-500 pl-2">
          {reason}
        </div>
      )}

      {coordId && (
        <p className="text-[10px] text-slate-700 truncate mt-1 font-mono">id {coordId}</p>
      )}
    </div>
  )
}
