import { SectionTitle } from './ui'
import {
  ComposedChart, Area, Line, Bar,
  XAxis, YAxis, Tooltip, Legend,
  ResponsiveContainer, ReferenceLine,
} from 'recharts'

// ── data-source metadata shown in the pipeline ──────────────────────────────
const SOURCES = [
  {
    id: 'openmeteo',
    label: 'Open-Meteo ECMWF IFS',
    desc: 'NWP surface forecast · temp / wind / humidity / cloud · 24 h · 1 h res',
    color: '#06b6d4',
    dot: 'bg-cyan-400',
  },
  {
    id: 'satellite',
    label: 'Satellite Radiation API',
    desc: 'GHI / DNI / diffuse · cloud shadow factor · solar production estimate',
    color: '#f59e0b',
    dot: 'bg-amber-400',
  },
  {
    id: 'glofas',
    label: 'GloFAS v4 Flood API',
    desc: 'River discharge ensemble · 30-day · risk level · peak m³/s',
    color: '#3b82f6',
    dot: 'bg-blue-400',
  },
  {
    id: 'fmi',
    label: 'FMI Kaisaniemi WFS',
    desc: 'Ground-truth obs · 10-min · bias correction + EWMA adaptive tracker',
    color: '#a78bfa',
    dot: 'bg-violet-400',
  },
  {
    id: 'lstm',
    label: 'LSTM AI Model',
    desc: 'Phase-3 deep learning weather predictor · uses all sources as input',
    color: '#10b981',
    dot: 'bg-emerald-400',
  },
]

// ── custom tooltip ───────────────────────────────────────────────────────────
function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 8, padding: '8px 12px', fontSize: 11,
    }}>
      <p style={{ color: '#94a3b8', marginBottom: 4 }}>{label}</p>
      {payload.map(p => (
        <p key={p.dataKey} style={{ color: p.color, margin: '2px 0' }}>
          {p.name}: <b>{p.value != null ? p.value : '—'}</b>
          {p.dataKey === 'temp' ? ' °C' : p.dataKey === 'wind' ? ' m/s' : p.dataKey === 'rain' ? ' mm' : ' %'}
        </p>
      ))}
    </div>
  )
}

export function ForecastSourcePanel({ weather }) {
  const h = weather?.current_utc_hour ?? new Date().getUTCHours()

  const temps  = weather?.temperature_24h   ?? []
  const winds  = weather?.wind_speed_24h    ?? []
  const cloud  = weather?.cloud_coverage_24h ?? []
  const precip = weather?.precipitation_24h ?? []
  const src    = weather?.satellite_source  ?? null
  const conf   = weather?.confidence != null ? (weather.confidence * 100).toFixed(0) : null

  // Build unified 24-h chart data, starting at current UTC hour
  const chartData = Array.from({ length: 24 }, (_, i) => {
    const idx = (h + i) % 24
    return {
      h: `${String((h + i) % 24).padStart(2, '0')}h`,
      temp:  temps[idx]  != null ? Math.round(temps[idx]  * 10) / 10 : null,
      wind:  winds[idx]  != null ? Math.round(winds[idx]  * 10) / 10 : null,
      cloud: cloud[idx]  != null ? Math.round(cloud[idx])             : null,
      rain:  precip[idx] != null ? Math.round(precip[idx] * 100) / 100 : null,
    }
  })

  const minT = temps.length ? Math.floor(Math.min(...temps) - 1) : -5
  const maxT = temps.length ? Math.ceil(Math.max(...temps)  + 1) :  15

  return (
    <div className="panel-live flex flex-col gap-4">
      <div className="flex items-start justify-between">
        <SectionTitle>24 h Forecast · Data Sources</SectionTitle>
        {conf && (
          <span className="text-xs pill bg-emerald-900/50 text-emerald-400 border border-emerald-700/40">
            AI conf {conf}%
          </span>
        )}
      </div>

      {/* ── 24-h multi-variable chart ─────────────────────────────────── */}
      <div className="h-52">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 4, right: 8, bottom: 0, left: -22 }}>
            <defs>
              <linearGradient id="tempFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#38bdf8" stopOpacity={0.25} />
                <stop offset="95%" stopColor="#38bdf8" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="cloudFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#64748b" stopOpacity={0.18} />
                <stop offset="95%" stopColor="#64748b" stopOpacity={0} />
              </linearGradient>
            </defs>

            <XAxis
              dataKey="h"
              tick={{ fill: '#64748b', fontSize: 9 }}
              tickLine={false}
              interval={5}
            />
            {/* Left Y: temperature */}
            <YAxis
              yAxisId="t"
              domain={[minT, maxT]}
              tick={{ fill: '#64748b', fontSize: 9 }}
              tickLine={false}
            />
            {/* Right Y: wind m/s + cloud % */}
            <YAxis
              yAxisId="r"
              orientation="right"
              domain={[0, 100]}
              tick={{ fill: '#64748b', fontSize: 9 }}
              tickLine={false}
            />

            <ReferenceLine yAxisId="t" y={0} stroke="#475569" strokeDasharray="2 3" />

            <Tooltip content={<ChartTooltip />} />
            <Legend
              wrapperStyle={{ fontSize: 10, color: '#94a3b8', paddingTop: 4 }}
              iconType="circle"
              iconSize={7}
            />

            {/* Cloud area (background) */}
            <Area
              yAxisId="r"
              type="monotone"
              dataKey="cloud"
              name="Cloud"
              stroke="#64748b"
              strokeWidth={0}
              fill="url(#cloudFill)"
              dot={false}
            />
            {/* Precipitation bars */}
            <Bar
              yAxisId="r"
              dataKey="rain"
              name="Rain"
              fill="#06b6d4"
              opacity={0.55}
              radius={[2,2,0,0]}
              maxBarSize={6}
            />
            {/* Wind line */}
            <Line
              yAxisId="r"
              type="monotone"
              dataKey="wind"
              name="Wind"
              stroke="#2dd4bf"
              strokeWidth={1.5}
              dot={false}
            />
            {/* Temperature area (foreground) */}
            <Area
              yAxisId="t"
              type="monotone"
              dataKey="temp"
              name="Temp"
              stroke="#38bdf8"
              strokeWidth={2}
              fill="url(#tempFill)"
              dot={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* ── Data-source pipeline ──────────────────────────────────────── */}
      <div className="border-t border-brand-600 pt-3">
        <p className="text-xs text-slate-500 mb-3 uppercase tracking-wider">Forecast pipeline</p>
        <div className="flex flex-col gap-2">
          {SOURCES.map((s, i) => (
            <div key={s.id} className="flex items-start gap-2.5">
              {/* vertical connector + dot */}
              <div className="flex flex-col items-center flex-shrink-0 mt-1" style={{ width: 14 }}>
                <div className={`w-2.5 h-2.5 rounded-full flex-shrink-0 ${s.dot}`} />
                {i < SOURCES.length - 1 && (
                  <div className="w-px flex-1 mt-0.5" style={{ minHeight: 16, background: 'rgba(100,116,139,0.25)' }} />
                )}
              </div>
              <div className="pb-2 min-w-0">
                <p className="text-xs font-medium" style={{ color: s.color }}>{s.label}</p>
                <p className="text-xs text-slate-500 mt-0.5 leading-snug">{s.desc}</p>
                {/* Show live value for openmeteo */}
                {s.id === 'openmeteo' && temps.length > 0 && (
                  <p className="text-xs text-slate-400 mt-0.5">
                    Now: {temps[h]?.toFixed(1)}°C · {winds[h]?.toFixed(1)} m/s · {Math.round(cloud[h] ?? 0)}% cloud
                    {src && <span className="text-slate-600 ml-2">· {src}</span>}
                  </p>
                )}
                {s.id === 'fmi' && weather?.fmi_obs?.temperature_c != null && (
                  <p className="text-xs text-slate-400 mt-0.5">
                    Obs: {weather.fmi_obs.temperature_c.toFixed(1)}°C
                    {weather.fmi_obs.wind_speed_ms != null && ` · ${weather.fmi_obs.wind_speed_ms.toFixed(1)} m/s`}
                    {weather.bias_stats?.method && (
                      <span className="text-violet-400 ml-2">· {weather.bias_stats.method}</span>
                    )}
                  </p>
                )}
                {s.id === 'glofas' && weather?.flood?.flood_risk_level && (
                  <p className="text-xs text-slate-400 mt-0.5">
                    Risk: <span className="text-blue-400">{weather.flood.flood_risk_level.toUpperCase()}</span>
                    {` · ${weather.flood.peak_discharge_m3s?.toFixed(1)} m³/s peak`}
                  </p>
                )}
                {s.id === 'satellite' && weather?.solar_production_kwh != null && (
                  <p className="text-xs text-slate-400 mt-0.5">
                    Solar: {weather.solar_production_kwh.toFixed(2)} kWh
                    {weather.ghi_24h?.[h] != null && ` · GHI ${Math.round(weather.ghi_24h[h])} W/m²`}
                  </p>
                )}
                {s.id === 'lstm' && conf && (
                  <p className="text-xs text-slate-400 mt-0.5">
                    Confidence: <span className="text-emerald-400">{conf}%</span>
                    {weather?.severe_weather?.length > 0 && (
                      <span className="text-accent-red ml-2">⚠ {weather.severe_weather.length} alert(s)</span>
                    )}
                  </p>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
