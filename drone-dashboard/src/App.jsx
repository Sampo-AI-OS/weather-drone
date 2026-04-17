import { useState } from 'react'
import { useDroneFeed } from './hooks/useDroneFeed'
import { ConnectionBadge } from './components/ui'
import { WeatherPanel } from './components/WeatherPanel'
import { EnergyPanel } from './components/EnergyPanel'
import { FloodPanel } from './components/FloodPanel'
import { CoordinationPanel } from './components/CoordinationPanel'
import { CoordAccuracyPanel } from './components/CoordAccuracyPanel'
import { AnomalyPanel } from './components/AnomalyPanel'
import { BiasPanel } from './components/BiasPanel'
import { DroneMapPanel } from './components/DroneMapPanel'
import { ForecastSourcePanel } from './components/ForecastSourcePanel'
import { SolarCalibrationPanel } from './components/SolarCalibrationPanel'
import { MultiModelPanel } from './components/MultiModelPanel'
import { AccuracyPanel } from './components/AccuracyPanel'
import { SpaceWeatherPanel } from './components/SpaceWeatherPanel'
import { SpotPricePanel } from './components/SpotPricePanel'
import EnergyIntelPanel from './components/EnergyIntelPanel'
import PriceForecastPanel from './components/PriceForecastPanel'
import { FleetStatusPanel } from './components/FleetStatusPanel'
import { DroneInfoPanel } from './components/DroneInfoPanel'
import FinlandEnergyHistoryPanel from './components/FinlandEnergyHistoryPanel'

// Lucide icons for tab navigation
import { Globe, TrendingUp, Zap, Shield, Cpu } from 'lucide-react'

const TABS = [
  { id: 'observatory', label: 'Observatory',  Icon: Globe,       desc: 'Live globe · NWP ensemble' },
  { id: 'science',     label: 'Science',      Icon: TrendingUp,  desc: 'Verification · Bias · Space weather' },
  { id: 'energy',      label: 'Energy',       Icon: Zap,         desc: 'Solar · DRES coordination' },
  { id: 'ops',         label: 'Ops',          Icon: Shield,      desc: 'Anomaly log · Alerts' },
  { id: 'drones',      label: 'Drones',       Icon: Cpu,         desc: 'Platform specs · Mission profiles' },
]

export default function App() {
  const {
    weather, energy, coordination, coordAccuracy,
    anomalies, fleet, bias, solar, accuracy, spaceWeather, spotPrice,
    intelligence, priceForecast,
    connected, lastPing,
  } = useDroneFeed()

  const [activeTab, setActiveTab] = useState('observatory')

  return (
    <div className="min-h-screen bg-brand-900 text-slate-100 font-mono">

      {/* ── Header ────────────────────────────────────────────── */}
      <header className="border-b border-brand-600 px-6 py-3 flex items-center justify-between sticky top-0 z-20 bg-brand-900/95 backdrop-blur">
        <div className="flex items-center gap-3">
          <div className="w-2 h-2 rounded-full bg-accent-cyan animate-pulse" />
          <h1 className="text-sm font-bold tracking-[0.25em] text-accent-cyan uppercase">
            Drone Weather Monitor
          </h1>
          <span className="text-slate-500 text-xs hidden sm:block">
            Helsinki · 60.17°N 24.94°E · DRES Integration
          </span>
        </div>
        <ConnectionBadge connected={connected} lastPing={lastPing} />
      </header>

      {/* ── Tab navigation ────────────────────────────────────── */}
      <nav className="sticky top-[49px] z-10 bg-brand-900/98 backdrop-blur border-b border-brand-600 px-6 flex gap-1 overflow-x-auto">
        {TABS.map(({ id, label, Icon, desc }) => (
          <button
            key={id}
            onClick={() => setActiveTab(id)}
            title={desc}
            className={[
              'flex items-center gap-1.5 px-4 py-2.5 text-xs font-bold tracking-[0.15em] uppercase',
              'transition-all duration-150 whitespace-nowrap border-b-2 -mb-px',
              activeTab === id
                ? 'border-accent-cyan text-accent-cyan'
                : 'border-transparent text-slate-500 hover:text-slate-300 hover:border-slate-600',
            ].join(' ')}
          >
            <Icon size={12} />
            {label}
          </button>
        ))}
      </nav>

      {/* ── Tab content ───────────────────────────────────────── */}
      <main className="p-4 md:p-6">

        {/* ── OBSERVATORY ────────────────────────────────────── */}
        {activeTab === 'observatory' && (
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {/* Globe + fleet status — 2 cols */}
            <div className="sm:col-span-2 xl:col-span-2">
              <DroneMapPanel weather={weather} fleet={fleet} />
            </div>
            {/* Live weather snapshot */}
            <div className="flex flex-col gap-4">
              <WeatherPanel weather={weather} />
            </div>
            {/* NWP source comparison — 2 cols */}
            <div className="sm:col-span-2 xl:col-span-2">
              <ForecastSourcePanel weather={weather} />
            </div>
            {/* Flood + bias stacked */}
            <div className="flex flex-col gap-4">
              <FloodPanel data={weather} />
              <BiasPanel data={weather} />
            </div>
            {/* Multi-model ensemble — full width */}
            <div className="sm:col-span-2 xl:col-span-3">
              <MultiModelPanel fleet={fleet} />
            </div>
          </div>
        )}

        {/* ── SCIENCE ────────────────────────────────────────── */}
        {activeTab === 'science' && (
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {/* NWP forecast verification — the main scientific content */}
            <div className="sm:col-span-2 xl:col-span-2">
              <AccuracyPanel accuracy={accuracy} />
            </div>
            {/* Space weather — NOAA SWPC */}
            <div className="flex flex-col gap-4">
              <SpaceWeatherPanel spaceWeather={spaceWeather} />
            </div>
            {/* Bias tracker — FMI Kaisaniemi observations */}
            <div className="sm:col-span-1 xl:col-span-1">
              <BiasPanel data={weather} />
            </div>
            {/* Flood — GloFAS v4 */}
            <div className="sm:col-span-1 xl:col-span-1">
              <FloodPanel data={weather} />
            </div>
          </div>
        )}

        {/* ── ENERGY ─────────────────────────────────────────── */}
        {activeTab === 'energy' && (
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {/* Fingrid solar GHI-bin calibration */}
            <div className="sm:col-span-2 xl:col-span-2">
              <SolarCalibrationPanel solar={solar} />
            </div>
            {/* RL energy optimizer */}
            <div className="flex flex-col gap-4">
              <EnergyPanel data={{ ...(weather ?? {}), ...(energy ?? {}) }} />
            </div>
            {/* Coordination decision accuracy — Vaihe 2 */}
            <div className="sm:col-span-2 xl:col-span-2">
              <CoordAccuracyPanel data={coordAccuracy} />
            </div>
            {/* Live DRES coordination state */}
            <div className="flex flex-col gap-4">
              <CoordinationPanel data={coordination} />
            </div>
            {/* WFEI — Energy Intelligence (fundamental price vs market) */}
            <div className="sm:col-span-1 xl:col-span-1">
              <EnergyIntelPanel intelligence={intelligence} />
            </div>
            {/* FI day-ahead spot prices — ENTSO-E */}
            <div className="sm:col-span-2 xl:col-span-2">
              <SpotPricePanel spotPrice={spotPrice} />
            </div>
            {/* WFEI 48h fundamental price forecast */}
            <div className="sm:col-span-2 xl:col-span-3">
              <PriceForecastPanel priceForecast={priceForecast} />
            </div>
            {/* Finland Energy History 2000–2024 + Merit Order analysis */}
            <div className="sm:col-span-2 xl:col-span-3">
              <FinlandEnergyHistoryPanel />
            </div>
          </div>
        )}

        {/* ── OPS ────────────────────────────────────────────── */}
        {activeTab === 'ops' && (
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {/* Full-width anomaly log */}
            <div className="sm:col-span-2 xl:col-span-3">
              <AnomalyPanel anomalies={anomalies} />
            </div>
            {/* Fleet telemetry — per-drone cards */}
            <div className="sm:col-span-2 xl:col-span-2">
              <FleetStatusPanel fleet={fleet} />
            </div>
            {/* Space weather risk summary */}
            <div className="flex flex-col gap-4">
              <SpaceWeatherPanel spaceWeather={spaceWeather} />
              {/* Flood risk */}
              <FloodPanel data={weather} />
            </div>
          </div>
        )}

        {/* ── DRONES ───────────────────────────────────────── */}
        {activeTab === 'drones' && (
          <DroneInfoPanel fleet={fleet} />
        )}

      </main>

      {/* ── Footer ────────────────────────────────────────────── */}
      <footer className="px-6 py-3 border-t border-brand-600 text-[10px] text-slate-700 flex flex-wrap gap-x-6 gap-y-1">
        <span>WebSocket · ws://localhost:8010/ws</span>
        <span>NWP: ECMWF IFS · NOAA GFS · DWD ICON · CAN GEM</span>
        <span>Ground truth: FMI Kaisaniemi · GloFAS v4 · NOAA SWPC</span>
        <span className="ml-auto">Fingrid CC 4.0 BY · Phase 3</span>
      </footer>

    </div>
  )
}
