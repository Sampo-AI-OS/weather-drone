import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  ReferenceLine, Legend,
} from 'recharts'
import { SectionTitle } from './ui'

const WMO = {
  0:'Clear sky', 1:'Mainly clear', 2:'Partly cloudy', 3:'Overcast',
  45:'Fog', 48:'Rime fog',
  51:'Light drizzle', 53:'Drizzle', 55:'Heavy drizzle',
  61:'Light rain', 63:'Rain', 65:'Heavy rain',
  71:'Light snow', 73:'Snow', 75:'Heavy snow',
  77:'Snow grains', 80:'Light showers', 81:'Showers', 82:'Heavy showers',
  85:'Snow showers', 86:'Heavy snow showers',
  95:'Thunderstorm', 96:'Thunderstorm + hail', 99:'Thunderstorm + heavy hail',
}

function wmoLabel(code) { return WMO[code] ?? `Code ${code}` }

function windCardinal(deg) {
  if (deg == null) return ''
  return ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'][
    Math.round(deg / 22.5) % 16
  ]
}

function windChill(tempC, windMs) {
  if (tempC == null || windMs == null || tempC > 10 || windMs < 1.3) return null
  const v = Math.pow(windMs * 3.6, 0.16)
  return 13.12 + 0.6215 * tempC - 11.37 * v + 0.3965 * tempC * v
}

function fmt(v, decimals = 1, unit = '') {
  if (v == null || v === undefined || (typeof v === 'number' && isNaN(v))) return '—'
  return v.toFixed(decimals) + (unit ? ' ' + unit : '')
}

function BiasBar({ bias, confPct }) {
  if (bias == null) return null
  const clamp = Math.min(Math.max(bias / 5, -1), 1)  // normalise to [-1,1] over ±5°C
  const right  = clamp >= 0
  const widthPct = Math.abs(clamp) * 50
  return (
    <div className="mt-1">
      <div className="flex justify-between text-[10px] text-slate-500 mb-0.5">
        <span>NWP cold bias</span>
        <span>NWP warm bias</span>
      </div>
      <div className="relative h-2 bg-brand-700 rounded-full overflow-hidden">
        <div
          className="absolute top-0 h-full rounded-full"
          style={{
            left: right ? '50%' : `${50 - widthPct}%`,
            width: `${widthPct}%`,
            background: right ? '#f87171' : '#60a5fa',
          }}
        />
        <div className="absolute left-1/2 top-0 h-full w-px bg-slate-500 -translate-x-px" />
      </div>
      <div className="flex justify-between text-[10px] text-slate-500 mt-0.5">
        <span></span>
        <span>NWP bias {bias > 0 ? '+' : ''}{fmt(bias)}°C · conf {confPct ?? '—'}%</span>
      </div>
    </div>
  )
}

export function WeatherPanel({ weather }) {
  if (!weather) return (
    <div className="panel-live flex items-center justify-center text-slate-500 text-sm h-full">
      Waiting for data…
    </div>
  )

  const h = weather.current_utc_hour ?? new Date().getUTCHours()

  // NWP values at current hour
  const nwpTemp   = weather.temperature_24h?.[h]   ?? null
  const nwpWind   = weather.wind_speed_24h?.[h]    ?? null
  const nwpCloud  = weather.cloud_cover_24h?.[h]   ?? null
  const nwpPrecip = weather.precipitation_24h?.[h] ?? null
  const nwpPres   = weather.pressure_24h?.[h]      ?? null
  const wCode     = weather.weathercode_24h?.[h]   ?? weather.weathercode_24h?.[0] ?? null

  // FMI observations + bias/confidence
  const fmi   = weather.fmi_obs ?? {}
  const bias  = weather.bias_stats ?? {}
  const tempBias = nwpTemp != null && fmi.temperature_c != null
    ? nwpTemp - fmi.temperature_c : null
  const confPct = bias.confidence != null ? Math.round(bias.confidence * 100) : null

  // Derived quantities from FMI
  const dewDep    = fmi.temperature_c != null && fmi.dewpoint_c != null
    ? fmi.temperature_c - fmi.dewpoint_c : null
  const wChillVal = windChill(fmi.temperature_c, fmi.wind_speed_ms)

  // Build 24h chart data (NWP only — FMI gives single obs dot)
  const chartData = (weather.temperature_24h ?? []).map((t, i) => ({
    h: i,
    nwp: t != null ? parseFloat(t.toFixed(1)) : null,
    fmiDot: i === h && fmi.temperature_c != null ? parseFloat(fmi.temperature_c.toFixed(1)) : null,
  }))

  return (
    <div className="panel-live flex flex-col gap-4">
      <SectionTitle>Atmospheric Conditions · Helsinki</SectionTitle>

      {/* Weather code + drone altitude */}
      {wCode != null && (
        <div className="flex items-center justify-between text-xs">
          <span className="px-2 py-0.5 rounded-full bg-brand-700 text-cyan-300 font-medium">
            {wmoLabel(wCode)}
          </span>
          <span className="text-slate-500">
            Alt {fmt(weather.drone_altitude_m != null ? weather.drone_altitude_m / 1000 : null, 0)} km ·
            UTC {String(h).padStart(2, '0')}:00
          </span>
        </div>
      )}

      {/* NWP vs FMI comparison table */}
      <div>
        <div className="grid grid-cols-4 text-[10px] font-semibold text-slate-500 uppercase tracking-wider mb-1 px-1">
          <span>Variable</span>
          <span className="text-cyan-400">ECMWF NWP</span>
          <span className="text-amber-400">FMI Obs</span>
          <span>Δ (NWP−obs)</span>
        </div>
        <div className="divide-y divide-brand-700 text-xs">
          {/* Temperature */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Temperature</span>
            <span className="text-cyan-300 font-mono">{fmt(nwpTemp)}°C</span>
            <span className="text-amber-300 font-mono">{fmt(fmi.temperature_c)}°C</span>
            <span className={`font-mono ${tempBias != null ? (tempBias > 0 ? 'text-red-400' : 'text-blue-400') : 'text-slate-500'}`}>
              {tempBias != null ? `${tempBias > 0 ? '+' : ''}${fmt(tempBias)}°C` : '—'}
            </span>
          </div>
          {/* Wind */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Wind</span>
            <span className="text-cyan-300 font-mono">{fmt(nwpWind)} m/s</span>
            <span className="text-amber-300 font-mono">
              {fmt(fmi.wind_speed_ms)} m/s {windCardinal(fmi.wind_direction)}
            </span>
            <span className="text-slate-500 font-mono">
              {nwpWind != null && fmi.wind_speed_ms != null
                ? `${(nwpWind - fmi.wind_speed_ms) > 0 ? '+' : ''}${fmt(nwpWind - fmi.wind_speed_ms)} m/s`
                : '—'}
            </span>
          </div>
          {/* Wind gust */}
          {fmi.wind_gust_ms != null && (
            <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
              <span className="text-slate-400">Wind gust</span>
              <span className="text-slate-500 font-mono">—</span>
              <span className="text-amber-300 font-mono">{fmt(fmi.wind_gust_ms)} m/s</span>
              <span className="text-slate-500">obs only</span>
            </div>
          )}
          {/* Cloud cover */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Cloud cover</span>
            <span className="text-cyan-300 font-mono">{nwpCloud != null ? `${Math.round(nwpCloud)}%` : '—'}</span>
            <span className="text-amber-300 font-mono">
              {fmi.cloud_oktas != null ? `${fmi.cloud_oktas}/8 oktas` : '—'}
            </span>
            <span className="text-slate-500">—</span>
          </div>
          {/* Pressure */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Pressure</span>
            <span className="text-cyan-300 font-mono">{nwpPres != null ? `${Math.round(nwpPres)} hPa` : '—'}</span>
            <span className="text-amber-300 font-mono">{fmi.pressure_hpa != null ? `${fmi.pressure_hpa.toFixed(1)} hPa` : '—'}</span>
            <span className="text-slate-500 font-mono">
              {nwpPres != null && fmi.pressure_hpa != null
                ? `${(nwpPres - fmi.pressure_hpa) > 0 ? '+' : ''}${fmt(nwpPres - fmi.pressure_hpa)} hPa`
                : '—'}
            </span>
          </div>
          {/* Humidity */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Humidity</span>
            <span className="text-slate-500">—</span>
            <span className="text-amber-300 font-mono">{fmi.humidity_pct != null ? `${Math.round(fmi.humidity_pct)}%` : '—'}</span>
            <span className="text-slate-500">obs only</span>
          </div>
          {/* Dew point */}
          {fmi.dewpoint_c != null && (
            <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
              <span className="text-slate-400">Dew point</span>
              <span className="text-slate-500">—</span>
              <span className="text-amber-300 font-mono">{fmt(fmi.dewpoint_c)}°C</span>
              <span className="text-slate-500 text-[10px]">
                {dewDep != null ? `Dep ${fmt(dewDep, 1)}°C` : '—'}
              </span>
            </div>
          )}
          {/* Precipitation */}
          <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
            <span className="text-slate-400">Precip (1h)</span>
            <span className="text-cyan-300 font-mono">{nwpPrecip != null ? `${fmt(nwpPrecip)} mm` : '—'}</span>
            <span className="text-amber-300 font-mono">
              {fmi.precipitation_mm != null ? `${fmt(fmi.precipitation_mm)} mm` : '—'}
            </span>
            <span className="text-slate-500">—</span>
          </div>
          {/* Snow depth */}
          {fmi.snow_depth_cm != null && (
            <div className="grid grid-cols-4 py-1 px-1 hover:bg-brand-700/30">
              <span className="text-slate-400">Snow depth</span>
              <span className="text-slate-500">—</span>
              <span className="text-amber-300 font-mono">{fmi.snow_depth_cm} cm</span>
              <span className="text-slate-500">—</span>
            </div>
          )}
        </div>
      </div>

      {/* Derived quantities */}
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div className="bg-brand-700/40 rounded-lg p-2 text-center">
          <div className="text-slate-500 text-[10px] mb-0.5">Wind chill</div>
          <div className="text-white font-medium">
            {wChillVal != null ? `${wChillVal.toFixed(1)}°C` : '—'}
          </div>
          <div className="text-slate-600 text-[10px]">ISO 11079</div>
        </div>
        <div className="bg-brand-700/40 rounded-lg p-2 text-center">
          <div className="text-slate-500 text-[10px] mb-0.5">April normal</div>
          <div className={`font-medium ${fmi.temperature_c != null ? ((fmi.temperature_c - 4.8) > 0 ? 'text-red-400' : 'text-blue-400') : 'text-white'}`}>
            {fmi.temperature_c != null
              ? `${(fmi.temperature_c - 4.8) > 0 ? '+' : ''}${(fmi.temperature_c - 4.8).toFixed(1)}°C`
              : '—'}
          </div>
          <div className="text-slate-600 text-[10px]">vs 4.8°C mean</div>
        </div>
        <div className="bg-brand-700/40 rounded-lg p-2 text-center">
          <div className="text-slate-500 text-[10px] mb-0.5">Wind dir</div>
          <div className="text-slate-200 font-medium">
            {fmi.wind_direction != null ? `${windCardinal(fmi.wind_direction)} ${Math.round(fmi.wind_direction)}°` : '—'}
          </div>
          <div className="text-slate-600 text-[10px]">FMI obs</div>
        </div>
      </div>

      {/* EWMA bias correction bar */}
      <BiasBar bias={tempBias} confPct={confPct} />

      {/* 24h temperature chart */}
      {chartData.length > 0 && (
        <div>
          <div className="text-xs text-slate-500 mb-1">24h temperature (NWP) · FMI obs dot</div>
          <ResponsiveContainer width="100%" height={90}>
            <AreaChart data={chartData} margin={{ top: 4, right: 4, left: -28, bottom: 0 }}>
              <CartesianGrid strokeDasharray="2 4" stroke="#1e3a5f" />
              <XAxis
                dataKey="h"
                tickFormatter={v => v % 6 === 0 ? `${String(v).padStart(2,'0')}:00` : ''}
                tick={{ fontSize: 9, fill: '#475569' }}
              />
              <YAxis tick={{ fontSize: 9, fill: '#475569' }} />
              <Tooltip
                formatter={(v, name) => [v != null ? `${v}°C` : '—', name === 'nwp' ? 'ECMWF NWP' : 'FMI obs']}
                labelFormatter={l => `UTC ${String(l).padStart(2,'0')}:00`}
                contentStyle={{ background: '#0f2744', border: '1px solid #1e3a5f', borderRadius: 6, fontSize: 11 }}
              />
              <ReferenceLine y={0} stroke="#475569" strokeDasharray="3 3" />
              <ReferenceLine y={4.8} stroke="#f59e0b" strokeDasharray="4 2" strokeOpacity={0.4}
                label={{ value: 'Apr avg', fill: '#f59e0b', fontSize: 9, position: 'left', opacity: 0.6 }} />
              <Area type="monotone" dataKey="nwp" stroke="#38bdf8" fill="#38bdf820" strokeWidth={1.5} dot={false} name="ECMWF NWP" />
              <Area type="monotone" dataKey="fmiDot" stroke="none" fill="#fbbf24" strokeWidth={0}
                dot={{ r: 4, fill: '#fbbf24', stroke: '#fff', strokeWidth: 1.5 }} name="FMI obs"
                activeDot={{ r: 5 }} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}