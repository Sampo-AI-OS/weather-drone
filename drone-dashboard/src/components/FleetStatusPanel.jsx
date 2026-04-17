/**
 * FleetStatusPanel — per-drone environmental conditions for OPS tab
 *
 * Each card shows three sections:
 *   1. In-flight (altitude)  — actual air conditions the drone is flying in
 *   2. Surface below         — ground-level NWP weather at that location
 *   3. Solar & energy        — GHI, clear-sky, precipitation, humidity
 */
import { SectionTitle } from './ui'
import { Signal, Battery, Thermometer, Wind, Cloud, TriangleAlert, Sun, Droplets, Gauge, ArrowUp } from 'lucide-react'

const STATUS_META = {
  nominal:     { color: '#22c55e', label: 'NOMINAL' },
  warning:     { color: '#f97316', label: 'WARNING' },
  low_battery: { color: '#f97316', label: 'LOW BAT' },
  offline:     { color: '#ef4444', label: 'OFFLINE' },
}

function BatteryBar({ pct }) {
  const color = pct > 60 ? '#22c55e' : pct > 30 ? '#f97316' : '#ef4444'
  return (
    <div className="flex items-center gap-1.5">
      <Battery size={10} color={color} />
      <div className="flex-1 h-1.5 rounded-full bg-slate-700 overflow-hidden min-w-[40px]">
        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${pct}%`, backgroundColor: color }} />
      </div>
      <span className="text-[10px] font-bold tabular-nums" style={{ color }}>{pct.toFixed(0)}%</span>
    </div>
  )
}

function SolarBar({ ghi, clearSky }) {
  if (ghi == null) return <span className="text-[10px] text-slate-600">—</span>
  const max = clearSky > 0 ? clearSky : 1000
  const pct = Math.min(100, (ghi / max) * 100)
  const color = pct > 60 ? '#fbbf24' : pct > 20 ? '#f97316' : '#64748b'
  return (
    <div className="flex items-center gap-1.5 flex-1">
      <div className="flex-1 h-1.5 rounded-full bg-slate-700 overflow-hidden min-w-[32px]">
        <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: color }} />
      </div>
      <span className="text-[10px] tabular-nums font-bold" style={{ color }}>{ghi.toFixed(0)} W/m²</span>
    </div>
  )
}

function SpreadBadge({ spread }) {
  const color = spread <= 0.5 ? '#22c55e' : spread <= 1.5 ? '#facc15' : '#f97316'
  return (
    <span className="text-[10px] tabular-nums" style={{ color }}>±{spread.toFixed(1)}°C</span>
  )
}

function Metric({ icon: Icon, iconColor, label, value, unit, valueColor }) {
  return (
    <div className="flex items-center gap-1 min-w-0">
      <Icon size={9} color={iconColor ?? '#94a3b8'} className="shrink-0" />
      <span className="text-[9px] text-slate-500 shrink-0">{label}</span>
      <span className="text-[10px] font-bold tabular-nums ml-auto truncate" style={{ color: valueColor ?? '#cbd5e1' }}>
        {value != null ? `${typeof value === 'number' ? value : value}${unit ?? ''}` : '—'}
      </span>
    </div>
  )
}

export function FleetStatusPanel({ fleet }) {
  if (!fleet?.drones?.length) {
    return (
      <div className="panel-live">
        <SectionTitle>Fleet Telemetry</SectionTitle>
        <p className="text-xs text-slate-500 py-2">Awaiting fleet data…</p>
      </div>
    )
  }

  const drones  = fleet.drones
  const summary = fleet.fleet_summary ?? {}
  const nc      = summary.network_consensus ?? {}
  const online  = summary.online ?? drones.filter(d => d.status !== 'offline').length

  return (
    <div className="panel-live flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <SectionTitle>Fleet Telemetry</SectionTitle>
        <div className="flex items-center gap-1.5 text-[10px]">
          <Signal size={10} className="text-accent-cyan" />
          <span className="text-accent-cyan font-bold">{online}</span>
          <span className="text-slate-500">/ {drones.length} online</span>
          {nc.bias_corrected && (
            <span className="ml-2 px-1.5 py-0.5 rounded text-[9px] bg-emerald-900/40 text-emerald-400 border border-emerald-700/40 uppercase tracking-wider">
              IDW bias-corrected
            </span>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-3">
        {drones.map(drone => {
          const meta   = STATUS_META[drone.status] ?? STATUS_META.nominal
          const nwp    = drone.nwp    ?? {}
          const sensor = drone.sensor ?? {}
          const solar  = drone.solar  ?? {}
          const lonDir = drone.lon >= 0 ? 'E' : 'W'
          const ghiPct = (solar.ghi_wm2 != null && solar.clear_sky_wm2 > 0)
            ? Math.round((solar.ghi_wm2 / solar.clear_sky_wm2) * 100)
            : null

          return (
            <div
              key={drone.id}
              className="rounded-xl border border-brand-600 bg-brand-800/60 overflow-hidden"
              style={{ borderLeftColor: drone.color, borderLeftWidth: 3 }}
            >
              {/* ── Header ─────────────────────────────────────────── */}
              <div className="flex items-center justify-between px-3 pt-2.5 pb-1.5">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-xs font-bold" style={{ color: drone.color }}>{drone.callsign}</span>
                  <span className="text-[10px] text-slate-400 truncate">{drone.name}</span>
                  <span className="text-[9px] px-1.5 py-0.5 rounded bg-brand-700 text-slate-500 leading-none">
                    {drone.role_desc ?? drone.role}
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-[9px] text-slate-600">
                    {drone.lat.toFixed(2)}°N {Math.abs(drone.lon).toFixed(2)}°{lonDir}
                  </span>
                  <span
                    className="text-[9px] font-bold tracking-wider px-1.5 py-0.5 rounded"
                    style={{ color: meta.color, backgroundColor: meta.color + '22' }}
                  >
                    {meta.label}
                  </span>
                </div>
              </div>

              {/* ── Section 1: In-flight / altitude conditions ───────── */}
              <div className="mx-3 mb-1.5">
                <div className="text-[9px] uppercase tracking-widest text-slate-600 mb-1">
                  ↑ In-flight · {drone.alt_km} km altitude
                </div>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
                  <Metric icon={Thermometer} iconColor="#f87171" label="Air temp" value={sensor.temp_c?.toFixed(1)} unit=" °C" valueColor="#fca5a5" />
                  <Metric icon={Gauge}       iconColor="#a78bfa" label="Pressure"  value={sensor.pressure_hpa?.toFixed(0)} unit=" hPa" valueColor="#c4b5fd" />
                  <Metric icon={Wind}        iconColor="#67e8f9" label="Wind"      value={sensor.wind_ms?.toFixed(1)} unit=" m/s" valueColor="#a5f3fc" />
                  <Metric icon={Sun}         iconColor="#fbbf24" label="TOA solar" value={sensor.toa_solar_wm2?.toFixed(1)} unit=" W/m²" valueColor="#fde68a" />
                </div>
              </div>

              {/* ── Section 2: Surface / ground conditions ───────────── */}
              <div className="mx-3 mb-1.5">
                <div className="text-[9px] uppercase tracking-widest text-slate-600 mb-1">
                  Surface conditions below
                </div>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
                  <Metric icon={Thermometer} iconColor="#fb923c" label="Temp"     value={nwp.temp_c?.toFixed(1)} unit=" °C" valueColor="#fed7aa" />
                  <Metric icon={Wind}        iconColor="#38bdf8" label="Wind"     value={nwp.wind_ms?.toFixed(1)} unit=" m/s" valueColor="#bae6fd" />
                  <Metric icon={Cloud}       iconColor="#94a3b8" label="Cloud"    value={nwp.cloud_pct?.toFixed(0)} unit=" %" valueColor="#cbd5e1" />
                  <div className="flex items-center gap-1 min-w-0">
                    <TriangleAlert size={9} color="#94a3b8" className="shrink-0" />
                    <span className="text-[9px] text-slate-500 shrink-0">Spread</span>
                    <span className="ml-auto">
                      {nwp.model_spread_c != null ? <SpreadBadge spread={nwp.model_spread_c} /> : <span className="text-[10px] text-slate-600">—</span>}
                    </span>
                  </div>
                </div>
              </div>

              {/* ── Section 3: Solar & environment ───────────────────── */}
              <div className="mx-3 mb-2">
                <div className="text-[9px] uppercase tracking-widest text-slate-600 mb-1">
                  Solar &amp; environment
                </div>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
                  {/* GHI bar */}
                  <div className="flex items-center gap-1 col-span-2 sm:col-span-2">
                    <Sun size={9} color="#fbbf24" className="shrink-0" />
                    <span className="text-[9px] text-slate-500 shrink-0">GHI</span>
                    <SolarBar ghi={solar.ghi_wm2} clearSky={solar.clear_sky_wm2} />
                    {ghiPct != null && (
                      <span className="text-[9px] text-slate-500 shrink-0">/ {solar.clear_sky_wm2?.toFixed(0)} cs</span>
                    )}
                  </div>
                  <Metric icon={Droplets}    iconColor="#60a5fa" label="Humid"   value={solar.humidity_pct?.toFixed(0)} unit=" %" valueColor="#93c5fd" />
                  <Metric icon={Droplets}    iconColor="#818cf8" label="Precip"  value={solar.precip_mm?.toFixed(1)} unit=" mm" valueColor="#a5b4fc" />
                </div>
              </div>

              {/* ── Battery bar + platform stats ─────────────────────── */}
              <div className="mx-3 mb-2.5 flex items-center gap-4">
                <div className="flex-1">
                  <BatteryBar pct={drone.battery_pct ?? 50} />
                </div>
                <span className="text-[9px] text-slate-600 shrink-0">
                  {drone.speed_ms} m/s · ↑{drone.uptime_h?.toFixed(1)}h
                </span>
              </div>
            </div>
          )
        })}
      </div>

      {/* ── Network consensus footer ─────────────────────────────── */}
      {nc.temp_c != null && (
        <div className="rounded-lg bg-brand-700/40 border border-brand-500/50 px-3 py-2 flex flex-wrap gap-x-5 gap-y-1 text-[10px]">
          <span className="text-slate-500 uppercase tracking-wider text-[9px]">IDW Consensus · {nc.node_count} nodes · {nc.models_used?.length} models</span>
          <span className="text-amber-300"><span className="text-slate-500">temp </span>{nc.temp_c?.toFixed(1)} °C <span className="text-slate-600">±{nc.temp_uncertainty_c?.toFixed(1)}</span></span>
          <span className="text-cyan-300"><span className="text-slate-500">wind </span>{nc.wind_ms?.toFixed(1)} m/s</span>
          <span className="text-slate-300"><span className="text-slate-500">cloud </span>{nc.cloud_pct?.toFixed(0)} %</span>
          <span className="text-violet-300"><span className="text-slate-500">pressure </span>{nc.pressure_hpa?.toFixed(0)} hPa</span>
          <span className="text-emerald-400 ml-auto font-bold">{((nc.confidence ?? 0) * 100).toFixed(0)}% conf</span>
        </div>
      )}
    </div>
  )
}

