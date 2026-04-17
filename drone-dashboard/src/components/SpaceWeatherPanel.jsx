import { Activity, Radio, Zap, AlertTriangle, Shield, Wifi } from 'lucide-react'
import { SectionTitle } from './ui'

// ── helpers ──────────────────────────────────────────────────────────────────

function fmt(v, decimals = 1, unit = '') {
  if (v == null || (typeof v === 'number' && isNaN(v))) return '—'
  return v.toFixed(decimals) + (unit ? '\u202f' + unit : '')
}

function kpColor(kp) {
  if (kp == null) return 'text-slate-500'
  if (kp >= 7)   return 'text-red-400'
  if (kp >= 5)   return 'text-orange-400'
  if (kp >= 4)   return 'text-yellow-400'
  if (kp >= 3)   return 'text-amber-300'
  return 'text-emerald-400'
}

function kpBarColor(kp) {
  if (kp == null) return '#475569'
  if (kp >= 7)   return '#f87171'
  if (kp >= 5)   return '#fb923c'
  if (kp >= 4)   return '#fbbf24'
  if (kp >= 3)   return '#fcd34d'
  return '#34d399'
}

function xrayColor(cls) {
  if (!cls || cls === 'unknown') return 'text-slate-500'
  if (cls.startsWith('X')) return 'text-red-400'
  if (cls.startsWith('M')) return 'text-orange-400'
  if (cls.startsWith('C')) return 'text-yellow-400'
  if (cls.startsWith('B')) return 'text-sky-400'
  return 'text-emerald-400'
}

function riskBadge(risk) {
  const styles = {
    low:      'bg-emerald-900/60 text-emerald-300 border-emerald-700',
    moderate: 'bg-yellow-900/60  text-yellow-300  border-yellow-700',
    high:     'bg-orange-900/60  text-orange-300  border-orange-700',
    severe:   'bg-red-900/60     text-red-300     border-red-700',
  }
  return styles[risk] ?? styles.low
}

function bzColor(bz) {
  if (bz == null) return 'text-slate-400'
  if (bz <= -10) return 'text-red-400'
  if (bz <= -5)  return 'text-orange-400'
  if (bz < 0)    return 'text-yellow-400'
  return 'text-emerald-400'
}

// ── Component ─────────────────────────────────────────────────────────────────

export function SpaceWeatherPanel({ spaceWeather: sw }) {
  const LOADING = !sw

  const kp       = sw?.kp_index
  const kpLabel  = sw?.kp_label  ?? 'unknown'
  const risk     = sw?.drone_risk ?? 'low'
  const reasons  = sw?.drone_risk_reasons ?? []
  const aurora   = sw?.aurora_visible
  const wind     = sw?.solar_wind_km_s
  const bz       = sw?.bz_nt
  const bt       = sw?.bt_nt
  const xray     = sw?.xray_class
  const proton   = sw?.proton_pfu
  const alerts   = sw?.alerts ?? []
  const source   = sw?.source ?? ''

  // Kp bar: scale 0-9 → 0-100%
  const kpPct = kp != null ? Math.min(100, (kp / 9) * 100) : 0

  const rows = [
    {
      label: 'Kp index',
      icon: <Activity size={11} />,
      value: kp != null ? `${fmt(kp, 1)} — ${kpLabel}` : '—',
      sub: aurora ? '⚡ Aurora possible ≥ 60°N' : null,
      color: kpColor(kp),
    },
    {
      label: 'Solar wind',
      icon: <Radio size={11} />,
      value: wind != null ? `${wind.toFixed(0)} km/s` : '—',
      sub: wind != null && wind > 600 ? 'fast stream' : null,
      color: wind != null && wind > 600 ? 'text-orange-400' : 'text-slate-300',
    },
    {
      label: 'IMF Bz',
      icon: <Wifi size={11} />,
      value: bz != null ? `${bz > 0 ? '+' : ''}${fmt(bz, 1)} nT` : '—',
      sub: bz != null ? (bz < -5 ? 'southward — geoeffective' : 'northward — benign') : null,
      color: bzColor(bz),
    },
    {
      label: 'IMF Bt',
      icon: null,
      value: bt != null ? `${fmt(bt, 1)} nT` : '—',
      sub: null,
      color: 'text-slate-300',
    },
    {
      label: 'X-ray class',
      icon: <Zap size={11} />,
      value: xray ?? '—',
      sub: xray && (xray.startsWith('M') || xray.startsWith('X')) ? 'HF comms impact' : null,
      color: xrayColor(xray),
    },
    {
      label: 'Proton flux',
      icon: null,
      value: proton != null ? `${proton.toFixed(1)} pfu` : '—',
      sub: proton != null && proton >= 10 ? 'radiation risk at altitude' : null,
      color: proton != null && proton >= 10 ? 'text-orange-400' : 'text-slate-300',
    },
  ]

  if (LOADING) {
    return (
      <div className="panel-live flex flex-col gap-2">
        <SectionTitle>Space Weather · Heliosphere</SectionTitle>
        <p className="text-xs text-slate-500">Awaiting NOAA SWPC data…</p>
      </div>
    )
  }

  return (
    <div className="panel-live flex flex-col gap-3">
      <SectionTitle>Space Weather · Heliosphere</SectionTitle>

      {/* Risk badge + source */}
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${riskBadge(risk)}`}>
          <Shield size={10} className="inline mr-1 -mt-0.5" />
          Drone risk: {risk.toUpperCase()}
        </span>
        {source.includes('synthetic') && (
          <span className="text-[10px] text-slate-500 italic">synthetic fallback</span>
        )}
        {source.includes('cached') && (
          <span className="text-[10px] text-slate-500 italic">cached</span>
        )}
      </div>

      {/* Kp bar */}
      <div>
        <div className="flex justify-between text-[10px] text-slate-500 mb-0.5">
          <span>Kp 0 — quiet</span>
          <span>Kp 9 — extreme</span>
        </div>
        <div className="relative h-2 rounded-full bg-brand-700 overflow-hidden">
          <div
            className="absolute top-0 left-0 h-full rounded-full transition-all duration-700"
            style={{ width: `${kpPct}%`, background: kpBarColor(kp) }}
          />
          {/* Storm threshold marker at Kp=5 */}
          <div className="absolute top-0 h-full w-px bg-orange-400/60" style={{ left: '55.5%' }} />
        </div>
        <div className="text-[9px] text-orange-400/60 mt-0.5" style={{ marginLeft: '55%' }}>storm</div>
      </div>

      {/* Data table */}
      <div>
        <div className="grid grid-cols-3 text-[10px] font-semibold text-slate-500 uppercase tracking-wider mb-1 px-1">
          <span>Parameter</span>
          <span className="col-span-2">Value</span>
        </div>
        <div className="divide-y divide-brand-700 text-xs">
          {rows.map(({ label, icon, value, sub, color }) => (
            <div key={label} className="grid grid-cols-3 py-1.5 px-1 hover:bg-brand-700/30">
              <span className="text-slate-400 flex items-center gap-1">
                {icon && <span className="text-slate-500">{icon}</span>}
                {label}
              </span>
              <div className={`col-span-2 ${color} font-mono`}>
                {value}
                {sub && <div className="text-[10px] text-slate-500 font-sans font-normal">{sub}</div>}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Risk reasons */}
      {reasons.length > 0 && (
        <div className="bg-orange-950/40 border border-orange-800/40 rounded-lg p-2 flex flex-col gap-1">
          {reasons.map((r, i) => (
            <div key={i} className="flex items-start gap-1.5 text-[11px] text-orange-300">
              <AlertTriangle size={11} className="mt-0.5 flex-shrink-0 text-orange-400" />
              <span>{r}</span>
            </div>
          ))}
        </div>
      )}

      {/* Active alerts */}
      {alerts.length > 0 && (
        <div className="flex flex-col gap-1">
          <div className="text-[10px] text-slate-500 uppercase tracking-wider">NOAA alerts</div>
          {alerts.slice(0, 3).map((a, i) => (
            <div key={i} className="text-[11px] text-red-300 bg-red-950/30 rounded px-2 py-1 truncate">
              {a}
            </div>
          ))}
        </div>
      )}

      {/* No issues banner */}
      {risk === 'low' && reasons.length === 0 && (
        <div className="flex items-center gap-2 text-xs text-emerald-400 bg-emerald-950/30 rounded-lg px-2 py-1.5">
          <Shield size={12} />
          <span>Space environment nominal — no drone impact expected</span>
        </div>
      )}
    </div>
  )
}
