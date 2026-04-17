import { SectionTitle } from './ui'
import { Cpu, Zap, Wind, Radio, Shield, Thermometer, Layers, MapPin, Battery, Activity, Antenna } from 'lucide-react'

// ── Platform specifications from Deepsite drone design document ──────────────
const PLATFORM_SPECS = [
  {
    id: 'airframe',
    Icon: Layers,
    title: 'Airframe',
    items: [
      { key: 'Materials',      value: 'GFRP + Ti-Al composite wingtips' },
      { key: 'Propulsion',     value: 'VTOL solar-electric hybrid' },
      { key: 'Altitude range', value: '15 – 60 km (stratospheric)' },
      { key: 'Aerodynamics',   value: 'Bifacial solar, 98% top-surface coverage' },
    ],
  },
  {
    id: 'energy',
    Icon: Zap,
    title: 'Energy System',
    items: [
      { key: 'Solar cells',    value: 'Bifacial, 28.5 % efficiency' },
      { key: 'Storage',        value: '10 kWh Li-S  (500 Wh/kg)' },
      { key: 'Transmission',   value: 'Microwave 2.45 GHz, max 50 kW' },
      { key: 'Safety cap',     value: 'power_output_kW ≤ 50 (plasma limit)' },
    ],
  },
  {
    id: 'sensors',
    Icon: Antenna,
    title: 'Sensor Suite',
    items: [
      { key: 'Optical',        value: '4K thermal + 8MP multispectral' },
      { key: 'Ranging',        value: 'LiDAR suite' },
      { key: 'Atmospheric',    value: 'Barometric, hygroscopic, ozone' },
      { key: 'Data rate',      value: '100 Mbps per drone' },
    ],
  },
  {
    id: 'ai',
    Icon: Cpu,
    title: 'AI Modules',
    items: [
      { key: 'Weather',        value: 'LSTM neural net (3-h snapshots)' },
      { key: 'Energy',         value: 'Reinforcement learning optimizer' },
      { key: 'Coordination',   value: 'Multi-agent DRES protocol' },
      { key: 'Anomaly',        value: 'ML-based predictive maintenance' },
    ],
  },
  {
    id: 'safety',
    Icon: Shield,
    title: 'Safety & Redundancy',
    items: [
      { key: 'Flight ctrl',    value: 'Triple modular redundancy (TMR)' },
      { key: 'Fail-safe',      value: 'Auto-descent on severity ≥ 3' },
      { key: 'Launch',         value: 'Autonomous catapult ≥ 80 m/s' },
      { key: 'Recovery',       value: 'GPS-guided landing gear' },
    ],
  },
]

// ── Drone profiles (design callsigns + locations) ────────────────────────────
const DRONE_PROFILES = [
  {
    id:        'HEL-α',
    color:     '#22d3ee',
    role:      'Primary',
    city:      'Helsinki',
    lat:        60.17, lon: 24.94,
    alt_km:     20,
    horizon_km: 650,
    mission:   'Continuous Nordic weather coverage + Fingrid DRES dispatch',
    tags:      ['DRES', 'Nordic hub'],
  },
  {
    id:        'OSL-β',
    color:     '#34d399',
    role:      'Secondary',
    city:      'Oslo',
    lat:        59.91, lon: 10.75,
    alt_km:     18,
    horizon_km: 610,
    mission:   'Norwegian coastal & mountain meteorology, low-cloud profiling',
    tags:      ['Coastal', 'Orographic'],
  },
  {
    id:        'BER-γ',
    color:     '#818cf8',
    role:      'Scientific',
    city:      'Bergen',
    lat:        60.39, lon:  5.32,
    alt_km:     22,
    horizon_km: 700,
    mission:   'North Sea storm-track monitoring, precipitation profiling',
    tags:      ['Storm-track', 'Precip'],
  },
  {
    id:        'REY-δ',
    color:     '#fb923c',
    role:      'Research',
    city:      'Reykjavik',
    lat:        64.14, lon: -21.90,
    alt_km:     25,
    horizon_km: 800,
    mission:   'Arctic / sub-Arctic upper-atmosphere sampling, space weather proxy',
    tags:      ['Arctic', 'Space Wx'],
  },
  {
    id:        'MOS-ε',
    color:     '#f472b6',
    role:      'Reserve',
    city:      'Moscow',
    lat:        55.76, lon: 37.62,
    alt_km:     15,
    horizon_km: 520,
    mission:   'Continental air-mass tracking, continental boundary layer',
    tags:      ['Continental', 'BL'],
  },
]

// ── Helpers ──────────────────────────────────────────────────────────────────
function fmt(v, digits = 1, unit = '') {
  if (v == null || isNaN(v)) return '—'
  return `${Number(v).toFixed(digits)}${unit}`
}

// ── Sub-components ───────────────────────────────────────────────────────────
function SpecCard({ Icon, title, items }) {
  return (
    <div className="bg-brand-800 border border-brand-600 rounded-lg p-4">
      <div className="flex items-center gap-2 mb-3">
        <Icon size={14} className="text-accent-cyan" />
        <span className="text-xs font-bold tracking-widest uppercase text-accent-cyan">{title}</span>
      </div>
      <dl className="space-y-1.5">
        {items.map(({ key, value }) => (
          <div key={key} className="flex items-start justify-between gap-3">
            <dt className="text-[11px] text-slate-500 shrink-0">{key}</dt>
            <dd className="text-[11px] text-slate-200 text-right">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function BatteryBar({ pct }) {
  const safe  = pct != null
  const color = !safe ? '#475569' : pct > 60 ? '#34d399' : pct > 25 ? '#fbbf24' : '#f87171'
  return (
    <div className="flex items-center gap-2 mt-1">
      <Battery size={11} style={{ color }} />
      <div className="flex-1 h-1.5 bg-brand-700 rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all"
          style={{ width: `${safe ? pct : 0}%`, backgroundColor: color }}
        />
      </div>
      <span className="text-[10px]" style={{ color }}>{safe ? `${pct.toFixed(0)}%` : '—'}</span>
    </div>
  )
}

function DroneCard({ profile, live }) {
  const d       = live ?? {}
  const sensor  = d.sensor  ?? {}
  const nwp     = d.nwp     ?? {}
  const solar   = d.solar   ?? {}
  const status  = d.status  ?? 'unknown'

  const statusColor = {
    nominal:     'text-emerald-400 bg-emerald-400/10 border-emerald-700',
    warning:     'text-yellow-400  bg-yellow-400/10  border-yellow-700',
    critical:    'text-red-400     bg-red-400/10     border-red-700',
    maintenance: 'text-slate-400   bg-slate-400/10   border-slate-600',
    unknown:     'text-slate-500   bg-slate-500/10   border-slate-700',
  }[status] ?? 'text-slate-500 bg-slate-500/10 border-slate-700'

  return (
    <div
      className="bg-brand-800 border border-brand-600 rounded-lg p-4"
      style={{ borderLeftColor: profile.color, borderLeftWidth: 3 }}
    >
      {/* Header */}
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-bold" style={{ color: profile.color }}>{profile.id}</span>
            <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border uppercase tracking-wide ${statusColor}`}>
              {status}
            </span>
          </div>
          <div className="flex items-center gap-1 mt-0.5 text-[11px] text-slate-500">
            <MapPin size={10} />
            {profile.city} · {profile.lat.toFixed(1)}°N {Math.abs(profile.lon).toFixed(1)}°{profile.lon < 0 ? 'W' : 'E'}
          </div>
        </div>
        <div className="text-right">
          <div className="text-xs text-slate-400">{profile.role}</div>
          <div className="text-[10px] text-slate-600">{profile.alt_km} km · {profile.horizon_km} km horizon</div>
        </div>
      </div>

      {/* Mission */}
      <p className="text-[11px] text-slate-400 mb-3 leading-relaxed">{profile.mission}</p>

      {/* Tags */}
      <div className="flex flex-wrap gap-1 mb-3">
        {profile.tags.map(t => (
          <span key={t} className="text-[10px] px-1.5 py-0.5 rounded bg-brand-700 text-slate-400 border border-brand-600">{t}</span>
        ))}
      </div>

      {/* Battery */}
      <BatteryBar pct={d.battery_pct} />

      {/* Live sensor strip */}
      {(sensor.temp_c != null || nwp.temp_c != null || solar.ghi_wm2 != null) && (
        <div className="mt-3 grid grid-cols-3 gap-2 border-t border-brand-700 pt-3">
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-slate-500 mb-0.5">
              <Thermometer size={10} />
              <span className="text-[9px] uppercase tracking-wider">Sensor</span>
            </div>
            <div className="text-xs font-mono text-blue-300">{fmt(sensor.temp_c, 1, '°C')}</div>
            <div className="text-[9px] text-slate-600">{fmt(sensor.pressure_hpa, 0, ' hPa')}</div>
          </div>
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-slate-500 mb-0.5">
              <Wind size={10} />
              <span className="text-[9px] uppercase tracking-wider">Surface</span>
            </div>
            <div className="text-xs font-mono text-emerald-300">{fmt(nwp.temp_c, 1, '°C')}</div>
            <div className="text-[9px] text-slate-600">{fmt(nwp.wind_ms, 1, ' m/s')}</div>
          </div>
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-slate-500 mb-0.5">
              <Zap size={10} />
              <span className="text-[9px] uppercase tracking-wider">Solar</span>
            </div>
            <div className="text-xs font-mono text-yellow-300">{fmt(solar.ghi_wm2, 0, ' W/m²')}</div>
            <div className="text-[9px] text-slate-600">{fmt(solar.humidity_pct, 0, '% RH')}</div>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Technical arrangement diagram ────────────────────────────────────────────
function TechnicalDiagram() {
  const leftLines = []
  for (let x = 70; x < 375; x += 16) {
    const t = (x - 50) / 330
    leftLines.push({ x, le: 164 - 5 * t, te: 180 + 5 * t })
  }
  const rightLines = []
  for (let x = 426; x < 748; x += 16) {
    const t = (x - 420) / 330
    rightLines.push({ x, le: 159 + 5 * t, te: 185 - 5 * t })
  }
  const motors = [[98, 164], [180, 161], [298, 160], [502, 160], [620, 161], [702, 164]]
  const specRow = [
    { label: 'AIRFRAME', value: 'GFRP + Ti-Al COMPOSITE',  x: 20 },
    { label: 'SOLAR',    value: '28.5 % EFF. · BIFACIAL',  x: 215 },
    { label: 'ENERGY',   value: '10 kWh Li-S · 500 Wh/kg', x: 410 },
    { label: 'AI',       value: 'LSTM + RL OPTIMIZER',      x: 605 },
  ]

  return (
    <div className="border border-brand-600 rounded-lg overflow-hidden">
      <svg
        viewBox="0 0 800 388"
        className="w-full"
        xmlns="http://www.w3.org/2000/svg"
        style={{ background: '#04080f', fontFamily: 'ui-monospace, Menlo, monospace' }}
      >
        <defs>
          <pattern id="diag-grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <path d="M20 0H0V20" fill="none" stroke="#0a1628" strokeWidth="0.5" />
          </pattern>
        </defs>

        {/* Background */}
        <rect width="800" height="388" fill="url(#diag-grid)" />

        {/* ── Header strip ──────────────────────────────────────── */}
        <rect x="0" y="0" width="800" height="22" fill="#040d1a" />
        <text x="14" y="14" fill="#22d3ee" fontSize="9" fontWeight="bold" letterSpacing="3">Sampo HAPS-W1</text>
        <text x="192" y="14" fill="#475569" fontSize="7.5" letterSpacing="1.5">·  STRATOSPHERIC WEATHER PLATFORM  ·  PLAN VIEW  ·  NOT TO SCALE</text>
        <text x="786" y="14" fill="#334155" fontSize="6.5" textAnchor="end">REV A</text>

        {/* ── Outer frame ───────────────────────────────────────── */}
        <rect x="10" y="25" width="778" height="298" fill="none" stroke="#1e3a5f" strokeWidth="0.75" />

        {/* ── WING ──────────────────────────────────────────────── */}
        <polygon
          points="50,164 380,159 420,159 750,164 750,180 420,185 380,185 50,180"
          fill="#071830" stroke="#22d3ee" strokeWidth="1.5"
        />

        {/* Solar cell vertical grid */}
        {leftLines.map(({ x, le, te }) => (
          <line key={`sl${x}`} x1={x} y1={le} x2={x} y2={te} stroke="#0e7490" strokeWidth="0.6" />
        ))}
        {rightLines.map(({ x, le, te }) => (
          <line key={`sr${x}`} x1={x} y1={le} x2={x} y2={te} stroke="#0e7490" strokeWidth="0.6" />
        ))}

        {/* ── FUSELAGE ──────────────────────────────────────────── */}
        <polygon
          points="400,91 409,105 409,195 407,258 400,272 393,258 391,195 391,105"
          fill="#0a1e42" stroke="#22d3ee" strokeWidth="1.5"
        />
        <line x1="400" y1="93" x2="400" y2="270" stroke="#0e4060" strokeWidth="0.5" strokeDasharray="4,3" />

        {/* ── V-TAIL FINS ───────────────────────────────────────── */}
        <polygon points="400,255 378,277 382,279 401,257" fill="#0a1e42" stroke="#22d3ee" strokeWidth="1" />
        <polygon points="400,255 422,277 418,279 399,257" fill="#0a1e42" stroke="#22d3ee" strokeWidth="1" />

        {/* ── MOTOR PODS ────────────────────────────────────────── */}
        {motors.map(([cx, cy], i) => (
          <g key={`mp${i}`}>
            <circle cx={cx} cy={cy} r="6" fill="#04080f" stroke="#22d3ee" strokeWidth="1.2" />
            <line x1={cx - 4} y1={cy} x2={cx + 4} y2={cy} stroke="#22d3ee" strokeWidth="0.6" />
            <line x1={cx} y1={cy - 4} x2={cx} y2={cy + 4} stroke="#22d3ee" strokeWidth="0.6" />
            <circle cx={cx} cy={cy} r="1.5" fill="#22d3ee" />
          </g>
        ))}

        {/* ── SENSOR NOSE ───────────────────────────────────────── */}
        <ellipse cx="400" cy="96" rx="6" ry="4" fill="#04080f" stroke="#f472b6" strokeWidth="1.2" />

        {/* ── MICROWAVE TX PANEL ────────────────────────────────── */}
        <rect x="393" y="228" width="14" height="9" rx="1.5" fill="#04080f" stroke="#fb923c" strokeWidth="1" />

        {/* ── WINGSPAN DIMENSION LINE ───────────────────────────── */}
        <line x1="50" y1="216" x2="750" y2="216" stroke="#22d3ee" strokeWidth="0.75" />
        <line x1="50" y1="212" x2="50" y2="220" stroke="#22d3ee" strokeWidth="0.75" />
        <line x1="750" y1="212" x2="750" y2="220" stroke="#22d3ee" strokeWidth="0.75" />
        <polygon points="56,213 50,216 56,219" fill="#22d3ee" />
        <polygon points="744,213 750,216 744,219" fill="#22d3ee" />
        <text x="400" y="228" fill="#22d3ee" fontSize="9" fontWeight="bold" textAnchor="middle" letterSpacing="2">WINGSPAN  ≈  30 m</text>

        {/* ── ANNOTATIONS ───────────────────────────────────────── */}

        {/* PV array */}
        <line x1="400" y1="148" x2="400" y2="158" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="400" y="145" fill="#94a3b8" fontSize="7.5" textAnchor="middle" letterSpacing="1">BIFACIAL PV ARRAY  ·  28.5% EFF.  ·  98% SURFACE COVERAGE</text>

        {/* Sensor nose */}
        <line x1="360" y1="80" x2="397" y2="93" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="228" y="79" fill="#94a3b8" fontSize="7" textAnchor="middle">LiDAR · OPTICAL · THERMAL</text>
        <text x="228" y="69" fill="#64748b" fontSize="6.5" textAnchor="middle">SENSOR PAYLOAD</text>

        {/* Motor pods */}
        <line x1="683" y1="152" x2="702" y2="162" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="716" y="150" fill="#94a3b8" fontSize="7.5" textAnchor="end">6× BLDC MOTORS</text>
        <text x="716" y="140" fill="#64748b" fontSize="6.5" textAnchor="end">DISTRIBUTED</text>

        {/* Materials left */}
        <line x1="52" y1="174" x2="64" y2="172" stroke="#334155" strokeWidth="0.5" strokeDasharray="2,2" />
        <text x="15" y="172" fill="#94a3b8" fontSize="7">GFRP</text>
        <text x="15" y="182" fill="#64748b" fontSize="6.5">Ti-Al TIPS</text>

        {/* AI module */}
        <line x1="389" y1="212" x2="332" y2="235" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="265" y="239" fill="#94a3b8" fontSize="7" textAnchor="middle">LSTM + RL WEATHER AI MODULE</text>

        {/* Battery */}
        <line x1="400" y1="274" x2="400" y2="290" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="400" y="300" fill="#94a3b8" fontSize="7.5" textAnchor="middle" letterSpacing="0.5">10 kWh Li-S BATTERY  ·  500 Wh/kg</text>

        {/* Microwave TX */}
        <line x1="408" y1="233" x2="455" y2="248" stroke="#334155" strokeWidth="0.75" strokeDasharray="3,2" />
        <text x="558" y="252" fill="#fb923c" fontSize="7" textAnchor="middle">MICROWAVE TX  ·  2.45 GHz  ·  ≤50 kW</text>

        {/* V-tail */}
        <line x1="421" y1="271" x2="444" y2="283" stroke="#334155" strokeWidth="0.5" strokeDasharray="2,2" />
        <text x="496" y="287" fill="#64748b" fontSize="6.5">V-TAIL CONFIG</text>

        {/* Altitude — upper right */}
        <text x="775" y="42" fill="#22d3ee" fontSize="7" textAnchor="end">ALT: 15–60 km</text>
        <text x="775" y="52" fill="#475569" fontSize="6.5" textAnchor="end">STRATOSPHERIC</text>

        {/* ── BOTTOM SPEC STRIP ─────────────────────────────────── */}
        <line x1="10" y1="325" x2="788" y2="325" stroke="#1e3a5f" strokeWidth="0.5" />
        <rect x="10" y="325" width="778" height="40" fill="#04090e" />
        {specRow.map(({ label, value, x }) => (
          <g key={label}>
            <text x={x} y="337" fill="#22d3ee" fontSize="6.5" fontWeight="bold" letterSpacing="1.5">{label}</text>
            <text x={x} y="349" fill="#94a3b8" fontSize="7.5">{value}</text>
          </g>
        ))}

        {/* ── FOOTER ROW ────────────────────────────────────────── */}
        <line x1="10" y1="367" x2="788" y2="367" stroke="#0f172a" strokeWidth="0.5" />
        <rect x="10" y="367" width="778" height="20" fill="#04080f" />
        <text x="20" y="379" fill="#334155" fontSize="6">DESIGNATION: Sampo HAPS-W1  ·  TYPE: STRATOSPHERIC WEATHER STATION  ·  ALT RANGE: 15–60 km  ·  SCALE: NTS  ·  DWG: DPS-W1-001-A</text>
      </svg>
    </div>
  )
}

// ── Risk table ───────────────────────────────────────────────────────────────
const RISKS = [
  { risk: 'Solar flare damage',    mitigation: 'Faraday cage on electronics; altitude reduction protocol' },
  { risk: 'Battery degradation',   mitigation: 'Li-S cycle extension via electrolyte additives' },
  { risk: 'Signal interference',   mitigation: 'Cognitive radio – 2.45 GHz band hopping' },
  { risk: 'Plasma discharge',      mitigation: 'Hard cap: power_output_kW ≤ 50 enforced by DB constraint' },
  { risk: 'Flight control failure', mitigation: 'Triple modular redundancy; auto-descent on severity ≥ 3' },
]

// ── Main export ──────────────────────────────────────────────────────────────
export function DroneInfoPanel({ fleet }) {
  // Build a map from drone id → live data for quick lookup
  const liveMap = {}
  if (Array.isArray(fleet?.drones)) {
    fleet.drones.forEach(d => { liveMap[d.id] = d })
  }

  return (
    <div className="space-y-8">

      {/* Platform overview */}
      <div>
        <SectionTitle>Platform Overview</SectionTitle>
        <p className="text-xs text-slate-400 mt-1 max-w-3xl leading-relaxed">
          High-Altitude Renewable Energy Drone — stratospheric observer and DRES dispatch node.
          GFRP/Ti-Al airframe with VTOL solar-electric propulsion. Bifacial photovoltaic cells at 28.5 % efficiency
          power a 10 kWh Li-S battery stack (500 Wh/kg) enabling indefinite station-keeping at 15–60 km altitude.
          Microwave energy transmission at 2.45 GHz (≤ 50 kW) supports remote grid injection without ionospheric disturbance.
        </p>
        <div className="mt-4">
          <TechnicalDiagram />
        </div>
      </div>

      {/* Spec cards grid */}
      <div>
        <SectionTitle>Hardware Specifications</SectionTitle>
        <div className="mt-3 grid gap-3 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
          {PLATFORM_SPECS.map(spec => (
            <SpecCard key={spec.id} {...spec} />
          ))}
        </div>
      </div>

      {/* Drone profiles */}
      <div>
        <SectionTitle>Fleet Profiles</SectionTitle>
        <div className="mt-3 grid gap-3 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
          {DRONE_PROFILES.map(p => (
            <DroneCard key={p.id} profile={p} live={liveMap[p.id]} />
          ))}
        </div>
      </div>

      {/* Risk table */}
      <div>
        <SectionTitle>Risk Register</SectionTitle>
        <div className="mt-3 overflow-x-auto rounded-lg border border-brand-600">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-brand-600 bg-brand-800">
                <th className="text-left px-4 py-2 text-slate-400 font-semibold uppercase tracking-widest w-1/3">Risk</th>
                <th className="text-left px-4 py-2 text-slate-400 font-semibold uppercase tracking-widest">Mitigation</th>
              </tr>
            </thead>
            <tbody>
              {RISKS.map(({ risk, mitigation }, i) => (
                <tr key={risk} className={i % 2 === 0 ? 'bg-brand-900' : 'bg-brand-800'}>
                  <td className="px-4 py-2 text-slate-300 font-medium">{risk}</td>
                  <td className="px-4 py-2 text-slate-400">{mitigation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

    </div>
  )
}
