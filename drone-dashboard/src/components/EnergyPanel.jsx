import { Metric, SectionTitle } from './ui'
import {
  ComposedChart, Area, Line, Bar,
  XAxis, YAxis, Tooltip, Legend,
  ResponsiveContainer, ReferenceLine,
} from 'recharts'

function GHITooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 6, padding: '6px 10px', fontSize: 10,
    }}>
      <p style={{ color: '#94a3b8', marginBottom: 2 }}>{label}</p>
      {payload.map(p => (
        <p key={p.dataKey} style={{ color: p.color, margin: '1px 0' }}>
          {p.name}: <b>{p.value ?? '—'}</b>
          {p.dataKey === 'ghi' ? ' W/m²'
            : p.dataKey === 'prod' || p.dataKey === 'clearsky' ? ' kWh'
            : ' %'}
        </p>
      ))}
    </div>
  )
}

export function EnergyPanel({ data }) {
  const h  = data?.current_utc_hour ?? new Date().getUTCHours()

  // Correct field names from satellite_weather_client
  const ghi24      = data?.shortwave_radiation_24h   ?? []
  const clearsky24 = data?.clear_sky_radiation_24h   ?? []
  const prod24     = data?.solar_production_kwh_24h  ?? []
  const cloud24    = data?.cloud_coverage_24h        ?? []
  const shadow24   = data?.cloud_shadow_factor_24h   ?? []

  // Current-hour values
  const ghiNow  = ghi24[h]  ?? null
  const prodNow = prod24[h] ?? null
  const csNow   = clearsky24[h] ?? null
  const shadowNow = shadow24[h] ?? null

  const ghi_avg = ghi24.length
    ? Math.round(ghi24.reduce((a, b) => a + b, 0) / ghi24.length)
    : null

  // From energy optimizer
  const powerKw    = data?.power_kW        ?? null
  const efficiency = data?.efficiency_score ?? null

  // 24h chart — GHI bar + clear-sky upper bound + production line
  const chartData = ghi24.slice(0, 24).map((g, i) => {
    const idx = (h + i) % 24
    return {
      h: `${String((h + i) % 24).padStart(2, '0')}h`,
      ghi:      ghi24[idx]      != null ? Math.round(ghi24[idx])      : null,
      clearsky: clearsky24[idx] != null ? Math.round(clearsky24[idx] * 0.168) : null, // scale to kWh/h approx
      prod:     prod24[idx]     != null ? +(prod24[idx].toFixed(2))   : null,
      cloud:    cloud24[idx]    != null ? Math.round(cloud24[idx])    : null,
    }
  })

  const maxGHI   = ghi24.length ? Math.max(...ghi24.filter(Boolean), 50) : 100
  const maxProd  = prod24.length ? Math.max(...prod24.filter(Boolean), 0.5) * 1.15 : 1

  return (
    <div className="panel-live flex flex-col gap-4">
      <SectionTitle>Energy &amp; Production</SectionTitle>

      <div className="grid grid-cols-2 gap-3">
        <Metric
          label="Solar Now"
          value={prodNow != null ? prodNow.toFixed(2) : null}
          unit="kWh/h"
          color="text-accent-amber"
        />
        <Metric
          label="GHI Now"
          value={ghiNow != null ? Math.round(ghiNow) : null}
          unit="W/m²"
          color="text-yellow-400"
        />
        <Metric
          label="Optimal Power"
          value={powerKw != null ? powerKw.toFixed(1) : null}
          unit="kW"
          color="text-accent-green"
        />
        <Metric
          label="Efficiency"
          value={efficiency != null ? (efficiency * 100).toFixed(0) : null}
          unit="%"
          color="text-emerald-400"
        />
      </div>

      {/* Clear-sky ratio indicator */}
      {shadowNow != null && (
        <div>
          <div className="flex justify-between text-[10px] text-slate-500 mb-0.5">
            <span>Cloud shadow fraction</span>
            <span className="text-amber-300">{(shadowNow * 100).toFixed(0)}% clear-sky</span>
          </div>
          <div className="h-1.5 rounded-full bg-brand-600 overflow-hidden">
            <div
              className="h-full rounded-full transition-all duration-700"
              style={{
                width: `${shadowNow * 100}%`,
                background: shadowNow > 0.7
                  ? '#f59e0b'
                  : shadowNow > 0.35
                  ? '#fcd34d'
                  : '#475569',
              }}
            />
          </div>
          <div className="flex justify-between text-[10px] text-slate-600 mt-0.5">
            <span>Full cloud</span>
            <span>Clear sky</span>
          </div>
        </div>
      )}

      {/* GHI irradiance + production 24h chart */}
      {chartData.length > 0 && (
        <div className="h-28 mt-1">
          <p className="text-[10px] text-slate-500 mb-1 uppercase tracking-wider">
            GHI irradiance + DRES production (24 h)
          </p>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 2, right: 0, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id="ghiFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#f59e0b" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#f59e0b" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="prodFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#34d399" stopOpacity={0.5} />
                  <stop offset="95%" stopColor="#34d399" stopOpacity={0} />
                </linearGradient>
              </defs>
              <XAxis dataKey="h" tick={{ fill: '#64748b', fontSize: 8 }} tickLine={false} interval={5} />
              <YAxis yAxisId="ghi" domain={[0, maxGHI * 1.1]} hide />
              <YAxis yAxisId="prod" orientation="right" domain={[0, maxProd]} hide />
              <Tooltip content={<GHITooltip />} />
              <Legend wrapperStyle={{ fontSize: 9, color: '#94a3b8', paddingTop: 2 }} iconSize={6} />
              {/* GHI area */}
              <Area yAxisId="ghi" type="monotone" dataKey="ghi" name="GHI"
                stroke="#f59e0b" strokeWidth={1.5} fill="url(#ghiFill)" dot={false} />
              {/* Cloud % bars (background) */}
              <Bar yAxisId="ghi" dataKey="cloud" name="Cloud%"
                fill="#334155" opacity={0.3} maxBarSize={4} />
              {/* Production area */}
              <Area yAxisId="prod" type="monotone" dataKey="prod" name="kWh"
                stroke="#34d399" strokeWidth={2} fill="url(#prodFill)" dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* GHI daily average */}
      {ghi_avg != null && (
        <p className="text-[10px] text-slate-500">
          24h avg GHI <span className="text-yellow-400">{ghi_avg} W/m²</span>
          {csNow != null && (
            <span className="ml-3">
              Clear-sky now <span className="text-slate-300">{Math.round(csNow)} W/m²</span>
            </span>
          )}
        </p>
      )}
    </div>
  )
}
