/**
 * AccuracyPanel — NWP model forecast accuracy tracker.
 *
 * Compares predictions made by each NWP model (ECMWF IFS, NOAA GFS,
 * DWD ICON, CAN GEM, and the IDW-weighted ENSEMBLE) against FMI
 * ground-truth observations from the Kaisaniemi metro network.
 *
 * Academic relevance:
 *   - MAE (Mean Absolute Error) is the primary skill metric for NWP
 *     evaluation (Wilks 2019: "Statistical Methods in Atmospheric Sciences").
 *   - RMSE penalises large errors more heavily — IEEE Geoscience standard.
 *   - Bias (signed) reveals systematic warm/cold offsets per model.
 *   - Lead-time MAE curve quantifies uncertainty growth (Lorenz 1969).
 *   - Real-time verification closes the observational learning loop:
 *     errors feed the EWMA bias tracker → adaptive correction each cycle.
 */
import { SectionTitle } from './ui'
import {
  BarChart, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine, LineChart, Line, Legend,
} from 'recharts'
import { CheckCircle2, AlertCircle, BarChart2 } from 'lucide-react'

const MODEL_COLORS = {
  ECMWF:    '#06b6d4',
  NOAA:     '#34d399',
  DWD:      '#f59e0b',
  CAN:      '#818cf8',
  ENSEMBLE: '#f472b6',
}
const MODEL_ORDER = ['ECMWF', 'NOAA', 'DWD', 'CAN', 'ENSEMBLE']

function ModelTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 6, padding: '6px 10px', fontSize: 10,
    }}>
      <p style={{ color: '#94a3b8', marginBottom: 2 }}>{label}</p>
      {payload.map(p => (
        <p key={p.dataKey} style={{ color: p.fill ?? p.color, margin: '1px 0' }}>
          {p.name}: <b>{p.value?.toFixed(3) ?? '—'}</b> °C
        </p>
      ))}
    </div>
  )
}

function TimeTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#0d1321', border: '1px solid #2a3f5f',
      borderRadius: 6, padding: '6px 10px', fontSize: 10,
    }}>
      <p style={{ color: '#94a3b8', marginBottom: 2 }}>{label?.slice(11, 16)} UTC</p>
      {payload.map(p => (
        <p key={p.dataKey} style={{ color: p.stroke ?? p.color, margin: '1px 0' }}>
          {p.name}: <b>{p.value?.toFixed(2) ?? '—'}</b> °C
        </p>
      ))}
    </div>
  )
}

// Colour a bias value: red = warm bias, blue = cold bias
function biasColour(bias) {
  if (bias == null) return '#94a3b8'
  return bias > 0.2 ? '#fb923c' : bias < -0.2 ? '#60a5fa' : '#34d399'
}

export function AccuracyPanel({ accuracy }) {
  const hasData   = accuracy?.has_data ?? false
  const perModel  = accuracy?.per_model  ?? {}
  const perLead   = accuracy?.per_lead   ?? {}
  const ts        = accuracy?.timeseries  ?? []
  const best      = accuracy?.best_model
  const nTotal    = accuracy?.n_total ?? 0

  // Build bar-chart data: per-model MAE
  const modelData = MODEL_ORDER
    .filter(m => perModel[m])
    .map(m => ({
      model:  m,
      mae:    perModel[m]?.mae_c,
      rmse:   perModel[m]?.rmse_c,
      bias:   perModel[m]?.bias_c,
      n:      perModel[m]?.n,
      color:  MODEL_COLORS[m] ?? '#94a3b8',
    }))

  // Build lead-time curve data
  const leadData = ['0h', '1h', '3h', '6h']
    .filter(k => perLead[k])
    .map(k => ({ lead: k, mae: perLead[k]?.mae_c, n: perLead[k]?.n }))

  // Build prediction-vs-actual time series (ENSEMBLE only, last 24 pts)
  const ensTs = ts
    .filter(r => r.model === 'ENSEMBLE' || !r.model)
    .slice(-24)
    .map(r => ({
      hour:      r.hour,
      predicted: r.predicted_c,
      actual:    r.actual_c,
    }))

  return (
    <div className="panel-live flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <SectionTitle>Forecast Verification</SectionTitle>
        <div className="flex items-center gap-2 text-xs">
          {hasData
            ? <><CheckCircle2 size={12} className="text-emerald-400" /><span className="text-emerald-400">{nTotal} samples</span></>
            : <><AlertCircle size={12} className="text-slate-500" /><span className="text-slate-500">Accumulating…</span></>
          }
        </div>
      </div>

      {!hasData ? (
        <div className="flex flex-col gap-2 text-xs text-slate-500">
          <p>Comparing NWP model forecasts against FMI Kaisaniemi observations.</p>
          <p>Accuracy metrics will appear once the first verification cycle completes (≈1 min after FMI data arrives).</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {MODEL_ORDER.map(m => (
              <span key={m} className="text-xs px-2 py-0.5 rounded-full"
                style={{ background: (MODEL_COLORS[m] ?? '#475569') + '22', color: MODEL_COLORS[m] ?? '#94a3b8', border: `1px solid ${MODEL_COLORS[m] ?? '#475569'}44` }}>
                {m}
              </span>
            ))}
          </div>
        </div>
      ) : (
        <>
          {/* Best model badge */}
          {best && (
            <div className="flex items-center gap-2 p-2 rounded-lg border text-xs"
              style={{ borderColor: (MODEL_COLORS[best] ?? '#475569') + '55', background: (MODEL_COLORS[best] ?? '#475569') + '11' }}>
              <BarChart2 size={13} style={{ color: MODEL_COLORS[best] ?? '#94a3b8' }} />
              <span className="text-slate-400">Best model (48 h window):</span>
              <span className="font-bold" style={{ color: MODEL_COLORS[best] ?? '#94a3b8' }}>{best}</span>
              {perModel[best]?.mae_c != null && (
                <span className="ml-auto text-slate-500">MAE {perModel[best].mae_c.toFixed(3)} °C</span>
              )}
            </div>
          )}

          {/* Per-model MAE bars */}
          {modelData.length > 0 && (
            <div>
              <p className="text-xs text-slate-500 mb-1">Temperature MAE per model (°C, lower = better)</p>
              <ResponsiveContainer width="100%" height={90}>
                <BarChart data={modelData} layout="vertical" barSize={11}
                  margin={{ top: 0, right: 8, bottom: 0, left: 40 }}>
                  <CartesianGrid horizontalCoordinatesGenerator={() => []} stroke="#1e293b" />
                  <XAxis type="number" tick={{ fill: '#64748b', fontSize: 9 }}
                    tickLine={false} axisLine={false} domain={[0, 'auto']} tickFormatter={v => v.toFixed(2)} />
                  <YAxis type="category" dataKey="model"
                    tick={{ fill: '#94a3b8', fontSize: 10 }} tickLine={false} axisLine={false} width={40} />
                  <Tooltip content={<ModelTooltip />} />
                  <Bar dataKey="mae" name="MAE" radius={[0, 3, 3, 0]}>
                    {modelData.map(d => (
                      <Cell key={d.model} fill={d.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Per-model summary table */}
          {modelData.length > 0 && (
            <div className="grid text-xs" style={{ gridTemplateColumns: 'auto repeat(4, 1fr)' }}>
              <span className="text-slate-600 pb-1">Model</span>
              <span className="text-slate-600 pb-1">MAE</span>
              <span className="text-slate-600 pb-1">RMSE</span>
              <span className="text-slate-600 pb-1">Bias</span>
              <span className="text-slate-600 pb-1">N</span>
              {modelData.map(d => (
                <>
                  <span key={`lbl-${d.model}`} style={{ color: d.color }} className="py-0.5 pr-2">{d.model}</span>
                  <span key={`mae-${d.model}`} className="py-0.5 text-slate-300">{d.mae?.toFixed(3) ?? '—'}</span>
                  <span key={`rmse-${d.model}`} className="py-0.5 text-slate-400">{d.rmse?.toFixed(3) ?? '—'}</span>
                  <span key={`bias-${d.model}`} className="py-0.5" style={{ color: biasColour(d.bias) }}>
                    {d.bias != null ? (d.bias > 0 ? '+' : '') + d.bias.toFixed(3) : '—'}
                  </span>
                  <span key={`n-${d.model}`} className="py-0.5 text-slate-500">{d.n}</span>
                </>
              ))}
            </div>
          )}

          {/* Lead-time MAE curve */}
          {leadData.length > 1 && (
            <div>
              <p className="text-xs text-slate-500 mb-1">Forecast skill vs lead time (ENSEMBLE, °C MAE)</p>
              <ResponsiveContainer width="100%" height={60}>
                <LineChart data={leadData} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="lead" tick={{ fill: '#64748b', fontSize: 9 }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fill: '#64748b', fontSize: 9 }} tickLine={false} axisLine={false}
                    domain={[0, 'auto']} tickFormatter={v => v.toFixed(2)} width={28} />
                  <Line type="monotone" dataKey="mae" name="MAE" stroke="#f472b6"
                    strokeWidth={1.5} dot={{ r: 3, fill: '#f472b6' }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Prediction vs actual time series */}
          {ensTs.length > 1 && (
            <div>
              <p className="text-xs text-slate-500 mb-1">ENSEMBLE prediction vs FMI actual (°C)</p>
              <ResponsiveContainer width="100%" height={80}>
                <LineChart data={ensTs} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="hour" tick={{ fill: '#64748b', fontSize: 8 }} tickLine={false}
                    axisLine={false} tickFormatter={v => v?.slice(11, 16)} interval="preserveStartEnd" />
                  <YAxis tick={{ fill: '#64748b', fontSize: 9 }} tickLine={false} axisLine={false}
                    domain={['auto', 'auto']} tickFormatter={v => v?.toFixed(1)} width={28} />
                  <Tooltip content={<TimeTooltip />} />
                  <Line type="monotone" dataKey="predicted" name="Predicted"
                    stroke="#f472b6" strokeWidth={1.5} dot={false} />
                  <Line type="monotone" dataKey="actual" name="FMI actual"
                    stroke="#34d399" strokeWidth={1.5} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}
    </div>
  )
}
