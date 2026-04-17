/**
 * CoordAccuracyPanel — DRES decision accuracy tracker (Critic agent).
 *
 * Records whether coordination recommendations proved correct 4 hours
 * after being issued, using actual satellite observations as ground truth.
 *
 * Verification rules (4h horizon):
 *   charge_now   → correct if actual_solar < solar_now × 0.50
 *   use_hydro    → correct if actual_precip > 5 mm/h
 *   defer_charge → correct if actual_solar > solar_now × 1.20
 *   sell_surplus → correct if |Δsolar| ≤ 20% of baseline
 *
 * Academic relevance:
 *   - EWMA (α=0.15) tracks slow-changing decision quality without
 *     over-weighting recent noise (Holt 1957; Brown 1959).
 *   - Per-action breakdown exposes systematic biases (e.g. over-caution
 *     on charge_now during partly-cloudy periods).
 *   - Nighttime periods (solar < 5 W/m²) are excluded from accuracy
 *     accounting — honest sample handling avoids inflated metrics.
 *   - Feeds future Policy Agent: low-accuracy actions trigger
 *     threshold recalibration (Reinforcement Learning loop).
 */
import { SectionTitle } from './ui'
import { CheckCircle2, AlertCircle, TrendingUp, Clock } from 'lucide-react'

// ── helpers ──────────────────────────────────────────────────────────────────

const ACTION_COLORS = {
  charge_now:   '#f59e0b',
  use_hydro:    '#06b6d4',
  defer_charge: '#8b5cf6',
  sell_surplus: '#10b981',
}

const ACTION_LABELS = {
  charge_now:   'Charge Now',
  use_hydro:    'Use Hydro',
  defer_charge: 'Defer Charge',
  sell_surplus: 'Sell Surplus',
}

// Returns Tailwind classes for a dot based on outcome
function dotClass(correct) {
  if (correct === 1)    return 'bg-emerald-400'
  if (correct === 0)    return 'bg-red-400'
  return 'bg-slate-600'   // pending / night
}

function dotTitle(item) {
  const t = item.at ? new Date(item.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''
  const label = ACTION_LABELS[item.action] ?? item.action
  const outcome = item.correct === 1 ? '✓ correct' : item.correct === 0 ? '✗ incorrect' : 'pending'
  const conf = item.conf != null ? `conf ${(item.conf * 100).toFixed(0)}%` : ''
  return `${t}  ${label}  ${outcome}  ${conf}`
}

// Horizontal accuracy bar
function ActionBar({ action, n, accuracy }) {
  const pct     = accuracy ?? 0
  const color   = ACTION_COLORS[action] ?? '#94a3b8'
  const label   = ACTION_LABELS[action] ?? action
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-24 text-slate-400 truncate">{label}</span>
      <div className="flex-1 h-1.5 bg-brand-600 rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-700"
          style={{ width: `${pct}%`, backgroundColor: color }}
        />
      </div>
      {accuracy != null
        ? <span className="w-8 text-right font-bold" style={{ color }}>{pct.toFixed(0)}%</span>
        : <span className="w-8 text-right text-slate-600">—</span>
      }
      <span className="text-slate-600 w-8 text-right">n={n}</span>
    </div>
  )
}

// ── Component ─────────────────────────────────────────────────────────────────

export function CoordAccuracyPanel({ data }) {
  const hasData      = data?.has_data ?? false
  const ewma         = data?.ewma_accuracy
  const overall      = data?.accuracy_pct
  const nJudged      = data?.n_judged  ?? 0
  const nTotal       = data?.n_total   ?? 0
  const perAction    = data?.per_action ?? {}
  const history      = data?.history   ?? []
  const updatedAt    = data?.updated_at

  // Reverse history so newest decisions appear on the right
  const dots = [...history].reverse().slice(0, 48)

  const ewmaColor = ewma == null  ? 'text-slate-500'
    : ewma >= 75                   ? 'text-emerald-400'
    : ewma >= 55                   ? 'text-amber-400'
    : 'text-red-400'

  const latestTs = updatedAt
    ? new Date(updatedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : null

  return (
    <div className="panel-live flex flex-col gap-4">

      {/* Header */}
      <div className="flex items-center justify-between">
        <SectionTitle>Decision Accuracy · Critic Agent</SectionTitle>
        <div className="flex items-center gap-2 text-xs">
          {hasData
            ? <><CheckCircle2 size={12} className="text-emerald-400" /><span className="text-emerald-400">{nJudged} judged</span></>
            : <><Clock size={12} className="text-slate-500" /><span className="text-slate-500">4h horizon pending…</span></>
          }
        </div>
      </div>

      {!hasData ? (
        <div className="text-xs text-slate-500 space-y-1 py-2">
          <p>Accumulating verification samples.</p>
          <p>Each decision is assessed 4 hours after being issued.</p>
          <p className="text-slate-600">Check back after the first horizon passes.</p>
        </div>
      ) : (
        <>
          {/* KPI row */}
          <div className="grid grid-cols-2 gap-3">
            <div className="bg-brand-700/50 rounded-lg p-3 border border-brand-500">
              <p className="text-[10px] text-slate-500 uppercase tracking-widest mb-1">EWMA accuracy</p>
              <p className={`text-2xl font-bold ${ewmaColor}`}>
                {ewma != null ? `${ewma.toFixed(1)}%` : '—'}
              </p>
              <p className="text-[10px] text-slate-600 mt-0.5">α = 0.15 weighted avg</p>
            </div>
            <div className="bg-brand-700/50 rounded-lg p-3 border border-brand-500">
              <p className="text-[10px] text-slate-500 uppercase tracking-widest mb-1">Overall hit-rate</p>
              <p className="text-2xl font-bold text-slate-200">
                {overall != null ? `${overall.toFixed(1)}%` : '—'}
              </p>
              <p className="text-[10px] text-slate-600 mt-0.5">{nJudged} / {nTotal} resolved</p>
            </div>
          </div>

          {/* Per-action breakdown */}
          <div className="space-y-2">
            <p className="text-[10px] text-slate-500 uppercase tracking-widest">Per-action accuracy</p>
            {Object.keys(ACTION_COLORS).map(a => {
              const s = perAction[a]
              if (!s) return null
              return (
                <ActionBar
                  key={a}
                  action={a}
                  n={s.n}
                  accuracy={s.accuracy_pct}
                />
              )
            })}
            {Object.keys(perAction).length === 0 && (
              <p className="text-xs text-slate-600">No per-action data yet.</p>
            )}
          </div>

          {/* Decision history dots */}
          {dots.length > 0 && (
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <p className="text-[10px] text-slate-500 uppercase tracking-widest">
                  Decision history  ←older  newer→
                </p>
                <div className="flex items-center gap-2 text-[10px] text-slate-600">
                  <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-emerald-400" />correct</span>
                  <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-red-400" />incorrect</span>
                  <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-slate-600" />pending</span>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                {dots.map((item, i) => (
                  <span
                    key={i}
                    title={dotTitle(item)}
                    className={`inline-block w-3 h-3 rounded-sm cursor-default transition-opacity ${dotClass(item.correct)}`}
                  />
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {latestTs && (
        <p className="text-[10px] text-slate-700 text-right mt-1">updated {latestTs}</p>
      )}
    </div>
  )
}
