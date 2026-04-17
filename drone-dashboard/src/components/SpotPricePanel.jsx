import { TrendingUp, TrendingDown, Minus, Zap, BarChart2, Clock } from 'lucide-react'
import { SectionTitle } from './ui'

// ── helpers ──────────────────────────────────────────────────────────────────

// Finnish electricity consumer price constants (2025)
const SAHKOVERO   = 2.8273   // c/kWh — electricity tax class I
const MARGINAALI  = 0.53     // c/kWh — typical exchange-rate contract margin
const ALV         = 1.255    // VAT 25.5 %

function spotToConsumer(eur_mwh) {
  if (eur_mwh == null) return null
  return (eur_mwh / 10 + SAHKOVERO + MARGINAALI) * ALV
}

// Exchange price only — matches porssisahkoa.fi (spot × VAT, no tax/margin)
function spotToExchange(eur_mwh) {
  if (eur_mwh == null) return null
  return (eur_mwh / 10) * ALV
}

function fmt(v, decimals = 2) {
  if (v == null || (typeof v === 'number' && isNaN(v))) return '—'
  return v.toFixed(decimals)
}

function priceColor(price, avg) {
  if (price == null || avg == null) return 'text-slate-400'
  if (price > avg * 1.3) return 'text-red-400'
  if (price > avg * 1.1) return 'text-orange-400'
  if (price < avg * 0.7) return 'text-emerald-400'
  if (price < avg * 0.9) return 'text-sky-400'
  return 'text-slate-200'
}

function barColor(price, avg) {
  if (price == null || avg == null) return '#475569'
  if (price > avg * 1.3) return '#f87171'
  if (price > avg * 1.1) return '#fb923c'
  if (price < avg * 0.7) return '#34d399'
  if (price < avg * 0.9) return '#38bdf8'
  return '#94a3b8'
}

function TrendIcon({ trend }) {
  if (trend === 'rising')  return <TrendingUp  size={14} className="text-red-400" />
  if (trend === 'falling') return <TrendingDown size={14} className="text-emerald-400" />
  return <Minus size={14} className="text-slate-400" />
}

function sourceBadge(source) {
  if (source === 'entsoe') return 'bg-emerald-900/60 text-emerald-300 border-emerald-700'
  return 'bg-slate-800/60 text-slate-400 border-slate-600'
}

// ── Component ─────────────────────────────────────────────────────────────────

export function SpotPricePanel({ spotPrice: sp }) {
  const LOADING = !sp

  const current   = sp?.current_price
  const avg       = sp?.avg_price
  const peak      = sp?.peak_price
  const offPeak   = sp?.off_peak_price
  const trend     = sp?.price_trend ?? 'stable'
  const source    = sp?.source ?? 'synthetic'
  const currency  = sp?.currency ?? 'EUR/MWh'
  const prices    = sp?.prices ?? []
  const fetchTs   = sp?.fetch_ts_utc
  const zone      = sp?.bidding_zone ?? '10YFI-1--------U'

  // Bar chart: 24 hours — EEST = UTC+3
  const EEST_OFFSET = 3
  const maxPrice = prices.length ? Math.max(...prices.map(p => p.price_eur_mwh)) : 1
  const currentHourEEST = (new Date().getUTCHours() + EEST_OFFSET) % 24

  const consumerNow  = spotToConsumer(current)
  const consumerAvg  = spotToConsumer(avg)
  const consumerPeak = spotToConsumer(peak)

  const stats = [
    { label: 'Current',  value: current != null ? `${fmt(current)} ${currency}` : '—', color: priceColor(current, avg), icon: <Zap size={11} /> },
    { label: 'Average',  value: avg     != null ? `${fmt(avg)} ${currency}` : '—',     color: 'text-slate-300',          icon: <BarChart2 size={11} /> },
    { label: 'Peak',     value: peak    != null ? `${fmt(peak)} ${currency}` : '—',     color: 'text-red-400',            icon: <TrendingUp size={11} /> },
    { label: 'Off-peak', value: offPeak != null ? `${fmt(offPeak)} ${currency}` : '—', color: 'text-sky-400',            icon: <Clock size={11} /> },
  ]

  return (
    <div className="bg-brand-800 border border-brand-600 rounded-lg p-4 space-y-4">
      <SectionTitle>
        <span className="flex items-center gap-2">
          <Zap size={13} className="text-yellow-400" />
          FI Spot Price
          <span className={`ml-1 text-[9px] px-1.5 py-0.5 rounded border font-bold uppercase tracking-wider ${sourceBadge(source)}`}>
            {source === 'entsoe' ? 'ENTSO-E' : 'synthetic'}
          </span>
        </span>
      </SectionTitle>

      {LOADING && (
        <p className="text-[11px] text-slate-500 animate-pulse">Fetching spot price data…</p>
      )}

      {!LOADING && (
        <>
          {/* Key stats */}
          <div className="grid grid-cols-2 gap-2">
            {stats.map(({ label, value, color, icon }) => (
              <div key={label} className="bg-brand-900/50 rounded p-2 space-y-0.5">
                <div className="flex items-center gap-1 text-[9px] text-slate-500 uppercase tracking-wider">
                  {icon} {label}
                </div>
                <div className={`text-sm font-bold font-mono ${color}`}>{value}</div>
              </div>
            ))}
          </div>

          {/* Consumer price strip */}
          {avg != null && (
            <div className="rounded-lg border border-yellow-500/30 bg-yellow-500/5 px-3 py-2 flex flex-col gap-1.5">
              {/* Row 1: Exchange price — matches porssisahkoa.fi */}
              <div className="flex items-center justify-between">
                <div className="flex flex-col">
                  <span className="text-[9px] text-slate-400 uppercase tracking-wider font-bold">Exchange price (spot+VAT)</span>
                  <span className="text-[8px] text-slate-600">matches porssisahkoa.fi</span>
                </div>
                <span className="text-xl font-bold font-mono text-yellow-300">
                  {fmt(spotToExchange(avg), 2)}
                  <span className="text-xs text-yellow-500 ml-1">c/kWh</span>
                </span>
              </div>
              {/* Row 2: Bill estimate — incl. electricity tax + margin */}
              <div className="flex items-center justify-between border-t border-yellow-500/10 pt-1.5">
                <div className="flex flex-col">
                  <span className="text-[9px] text-slate-400 uppercase tracking-wider font-bold">Estimated bill price</span>
                  <span className="text-[8px] text-slate-600 font-mono">
                    +{SAHKOVERO.toFixed(2)} elec.tax +{MARGINAALI.toFixed(2)} margin
                  </span>
                </div>
                <span className="text-xl font-bold font-mono text-orange-300">
                  {fmt(spotToConsumer(avg), 2)}
                  <span className="text-xs text-orange-500 ml-1">c/kWh</span>
                </span>
              </div>
              {/* Row 3: This hour / peak / off-peak */}
              <div className="flex gap-3 text-[9px] text-slate-500 border-t border-yellow-500/10 pt-1">
                {current != null && (
                  <span>This hour
                    <span className={`ml-1 ${priceColor(current, avg)}`}>{fmt(spotToExchange(current), 2)}</span>
                    <span className="text-slate-600"> / {fmt(spotToConsumer(current), 2)} c/kWh</span>
                  </span>
                )}
                {peak != null && (
                  <span className="ml-auto">Peak <span className="text-red-400">{fmt(spotToExchange(peak), 2)}</span> c/kWh</span>
                )}
              </div>
            </div>
          )}

          {/* Trend indicator */}
          <div className="flex items-center gap-2 text-xs">
            <span className="text-slate-500">Next 2h trend</span>
            <TrendIcon trend={trend} />
            <span className={
              trend === 'rising' ? 'text-red-400' :
              trend === 'falling' ? 'text-emerald-400' : 'text-slate-400'
            }>
              {trend}
            </span>
          </div>

          {/* 24h bar chart */}
          {prices.length > 0 && (
            <div>
              <div className="text-[9px] text-slate-500 uppercase tracking-wider mb-2">
                24h price profile (EEST local time)
              </div>
              <div className="flex items-end gap-px h-16">
                {prices.map((p) => {
                  const height = Math.max(4, (p.price_eur_mwh / maxPrice) * 100)
                  const hourEEST = (p.hour + EEST_OFFSET) % 24
                  const isCurrent = hourEEST === currentHourEEST
                  return (
                    <div
                      key={p.hour}
                      className="flex-1 relative group"
                      style={{ height: '100%', display: 'flex', alignItems: 'flex-end' }}
                    >
                      <div
                        style={{
                          width: '100%',
                          height: `${height}%`,
                          backgroundColor: isCurrent ? '#facc15' : barColor(p.price_eur_mwh, avg),
                          borderRadius: '1px 1px 0 0',
                          opacity: isCurrent ? 1 : 0.75,
                        }}
                      />
                      {/* Tooltip */}
                      <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-1 hidden group-hover:block z-10 bg-brand-900 border border-brand-600 rounded px-1.5 py-1 text-[9px] whitespace-nowrap pointer-events-none">
                        <span className="text-slate-400">klo {String(hourEEST).padStart(2, '0')}:00 </span>
                        <span className="text-slate-200 font-bold">{fmt(p.price_eur_mwh)} €/MWh</span>
                        <span className="text-yellow-300 ml-1">· {fmt(spotToExchange(p.price_eur_mwh), 2)} c/kWh</span>
                      </div>
                    </div>
                  )
                })}
              </div>
              {/* Hour labels in EEST */}
              <div className="flex justify-between text-[8px] text-slate-600 mt-0.5 px-0">
                {[0, 6, 12, 18, 23].map(h => {
                  // find the bar whose EEST hour = h
                  const utcH = (h - EEST_OFFSET + 24) % 24
                  return <span key={h}>{String(h).padStart(2, '0')}</span>
                })}
              </div>
            </div>
          )}

          {/* Zone + timestamp */}
          <div className="text-[9px] text-slate-600 flex justify-between">
            <span>{zone}</span>
            {fetchTs && <span>fetched {new Date(fetchTs).toLocaleTimeString('fi-FI', { hour: '2-digit', minute: '2-digit' })}</span>}
          </div>
        </>
      )}
    </div>
  )
}
