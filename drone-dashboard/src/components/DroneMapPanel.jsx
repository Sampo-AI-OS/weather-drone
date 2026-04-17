import { useEffect, useRef, useMemo } from 'react'
import { SectionTitle } from './ui'

const DRONE_NODES_FALLBACK = [
  { id:1, name:'Helsinki-Alpha',    callsign:'HEL-\u03b1', lat:60.1699, lon: 24.9384, alt_km:20, color:'#06b6d4', role:'primary'     },
  { id:2, name:'Svalbard-Bravo',    callsign:'SVL-\u03b2', lat:78.2232, lon: 15.6267, alt_km:25, color:'#818cf8', role:'arctic'      },
  { id:3, name:'Reykjavik-Charlie', callsign:'REY-\u03b3', lat:64.1355, lon:-21.8954, alt_km:22, color:'#34d399', role:'atlantic'    },
  { id:4, name:'Moscow-Delta',      callsign:'MSK-\u03b4', lat:55.7558, lon: 37.6173, alt_km:18, color:'#fb923c', role:'continental' },
  { id:5, name:'Bergen-Echo',       callsign:'BRG-\u03b5', lat:60.3913, lon:  5.3221, alt_km:21, color:'#f472b6', role:'inflow'      },
]
const EDGES_FALLBACK = [[1,5],[1,4],[1,2],[5,3],[2,5]]

function buildArcData(drones, rawEdges) {
  return rawEdges
    .map(([a, b]) => {
      const na = drones.find(d => d.id === a)
      const nb = drones.find(d => d.id === b)
      if (!na || !nb) return null
      return { fromLat: na.lat, fromLng: na.lon, toLat: nb.lat, toLng: nb.lon }
    })
    .filter(Boolean)
}

function applyGlobeData(g, drones, arcData) {
  g
    .pointsData(drones)
    .pointLat(d => d.lat)
    .pointLng(d => d.lon)
    .pointColor(d => d.color ?? '#06b6d4')
    .pointRadius(0.5)
    .pointAltitude(0.045)
    .pointResolution(14)
    .ringsData(drones)
    .ringLat(d => d.lat)
    .ringLng(d => d.lon)
    .ringColor(d => d.color ?? '#06b6d4')
    .ringMaxRadius(3.5)
    .ringPropagationSpeed(2.2)
    .ringRepeatPeriod(2000)
    .arcsData(arcData)
    .arcStartLat(d => d.fromLat)
    .arcStartLng(d => d.fromLng)
    .arcEndLat(d => d.toLat)
    .arcEndLng(d => d.toLng)
    .arcColor(() => ['rgba(56,189,248,0.05)', 'rgba(56,189,248,0.75)', 'rgba(56,189,248,0.05)'])
    .arcStroke(0.28)
    .arcDashLength(0.5)
    .arcDashGap(0.3)
    .arcDashAnimateTime(3500)
    .labelsData(drones)
    .labelLat(d => d.lat)
    .labelLng(d => d.lon)
    .labelText(d => d.callsign ?? d.name)
    .labelColor(d => d.color ?? '#ffffff')
    .labelSize(0.75)
    .labelDotRadius(0.32)
    .labelAltitude(0.05)
    .labelResolution(2)
}

export function DroneMapPanel({ weather, fleet }) {
  const containerRef = useRef(null)
  const globeRef     = useRef(null)
  const pendingRef   = useRef(null)
  const roRef        = useRef(null)

  const drones      = fleet?.drones             ?? DRONE_NODES_FALLBACK
  const summary     = fleet?.fleet_summary      ?? {}
  const consensus   = summary.network_consensus ?? null
  const onlineCount = summary.online            ?? drones.length
  const totalCount  = summary.total             ?? drones.length

  const arcData = useMemo(
    () => buildArcData(drones, fleet?.edges ?? EDGES_FALLBACK),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fleet]
  )

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    let destroyed = false

    import('globe.gl').then(({ default: Globe }) => {
      if (destroyed) return

      const w = el.clientWidth  || 420
      const h = el.clientHeight || 420

      const g = Globe({ animateIn: true })
        .globeImageUrl('//unpkg.com/three-globe/example/img/earth-blue-marble.jpg')
        .bumpImageUrl('//unpkg.com/three-globe/example/img/earth-topology.png')
        .backgroundImageUrl('//unpkg.com/three-globe/example/img/night-sky.png')
        .atmosphereColor('#4499ff')
        .atmosphereAltitude(0.19)
        .width(w)
        .height(h)
        (el)

      g.pointOfView({ lat: 68, lng: 15, altitude: 1.9 }, 1200)
      g.controls().autoRotate      = true
      g.controls().autoRotateSpeed = 0.22
      g.controls().enablePan       = false

      globeRef.current = g

      if (pendingRef.current) {
        applyGlobeData(g, pendingRef.current.drones, pendingRef.current.arcData)
        pendingRef.current = null
      } else {
        applyGlobeData(g, DRONE_NODES_FALLBACK, buildArcData(DRONE_NODES_FALLBACK, EDGES_FALLBACK))
      }

      roRef.current = new ResizeObserver(() => {
        if (globeRef.current) {
          globeRef.current.width(el.clientWidth).height(el.clientHeight)
        }
      })
      roRef.current.observe(el)
    })

    return () => {
      destroyed = true
      roRef.current?.disconnect()
      globeRef.current = null
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!globeRef.current) {
      pendingRef.current = { drones, arcData }
      return
    }
    applyGlobeData(globeRef.current, drones, arcData)
  }, [drones, arcData])

  return (
    <div className="panel-live flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <SectionTitle>Northern Hemisphere Drone Network</SectionTitle>
        <span className="text-xs text-accent-cyan animate-pulse font-medium">
          {onlineCount}/{totalCount} &#9679; LIVE
        </span>
      </div>

      <div className="flex justify-center">
        <div
          ref={containerRef}
          style={{
            width: '100%',
            maxWidth: 440,
            aspectRatio: '1 / 1',
            background: '#00000f',
            borderRadius: 8,
            overflow: 'hidden',
          }}
        />
      </div>

      {consensus && (
        <div className="border border-brand-600 rounded-lg px-3 py-2 text-xs">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-cyan-400 font-medium">
              IDW Network Consensus &rarr; Helsinki
            </span>
            <span className="text-slate-500">
              {consensus.total_observations ?? consensus.node_count} obs
              &nbsp;&middot;&nbsp;
              conf {Math.round((consensus.confidence ?? 0) * 100)}%
            </span>
          </div>
          {/* Models used badges */}
          {consensus.models_used?.length > 0 && (
            <div className="flex flex-wrap gap-1 mb-2">
              {consensus.models_used.map(m => (
                <span key={m}
                  className="px-1.5 py-0.5 rounded text-[9px] font-mono
                             bg-brand-700 border border-brand-500 text-cyan-300">
                  {m}
                </span>
              ))}
            </div>
          )}
          <div className="grid grid-cols-4 gap-2 text-center">
            <div>
              <div className="text-slate-500 text-[10px]">Temp</div>
              <div className="text-white font-medium">
                {consensus.temp_c != null ? `${consensus.temp_c.toFixed(1)}\u00b0C` : '\u2014'}
                {consensus.temp_uncertainty_c != null && (
                  <span className="text-slate-500 text-[10px] ml-1">
                    &plusmn;{consensus.temp_uncertainty_c.toFixed(1)}
                  </span>
                )}
              </div>
            </div>
            <div>
              <div className="text-slate-500 text-[10px]">Wind</div>
              <div className="text-cyan-300 font-medium">
                {consensus.wind_ms != null ? `${consensus.wind_ms.toFixed(1)} m/s` : '\u2014'}
              </div>
            </div>
            <div>
              <div className="text-slate-500 text-[10px]">Cloud</div>
              <div className="text-slate-200 font-medium">
                {consensus.cloud_pct != null ? `${Math.round(consensus.cloud_pct)}%` : '\u2014'}
              </div>
            </div>
            <div>
              <div className="text-slate-500 text-[10px]">Pressure</div>
              <div className="text-violet-300 font-medium">
                {consensus.pressure_hpa != null
                  ? `${Math.round(consensus.pressure_hpa)} hPa` : '\u2014'}
              </div>
            </div>
          </div>
          {/* Model spread indicator */}
          {consensus.avg_model_spread_c != null && (
            <div className="mt-1.5 flex items-center gap-2">
              <span className="text-slate-500 text-[10px]">Model agreement</span>
              <div className="flex-1 h-1 bg-brand-600 rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full transition-all"
                  style={{
                    width: `${Math.max(5, 100 - consensus.avg_model_spread_c * 25)}%`,
                    background: consensus.avg_model_spread_c < 1
                      ? '#34d399' : consensus.avg_model_spread_c < 2 ? '#fbbf24' : '#f87171',
                  }}
                />
              </div>
              <span className="text-[10px] text-slate-400">
                &plusmn;{consensus.avg_model_spread_c.toFixed(1)}&deg;C
              </span>
            </div>
          )}
          {/* FMI bias correction badge */}
          {consensus.bias_corrected && (
            <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
              <span className="px-1.5 py-0.5 rounded text-[9px] font-medium
                               bg-emerald-900/60 border border-emerald-500/40 text-emerald-300">
                ✓ FMI-calibrated
              </span>
              {consensus.bias_corrections && Object.entries(consensus.bias_corrections).map(([mid, bias]) => {
                const label = {ecmwf_ifs025:'ECMWF',gfs_seamless:'NOAA',icon_seamless:'DWD',gem_seamless:'CAN'}[mid] ?? mid
                const sign = bias >= 0 ? '+' : ''
                return (
                  <span key={mid}
                    className="px-1 py-0.5 rounded text-[9px] font-mono
                               bg-brand-700 border border-brand-500/40 text-slate-400">
                    {label}&nbsp;<span className={bias > 0.5 ? 'text-amber-400' : bias < -0.5 ? 'text-sky-400' : 'text-slate-300'}>
                      {sign}{bias.toFixed(1)}&deg;
                    </span>
                  </span>
                )
              })}
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-5 gap-1.5 text-center">
        {drones.map(drone => {
          const nwpT   = drone.nwp?.temp_c ?? null
          const bat    = drone.battery_pct ?? null
          const models = drone.models      ?? {}
          const nMod   = Object.keys(models).length
          const spread = drone.nwp?.model_spread_c ?? null
          return (
            <div
              key={drone.id}
              className="bg-brand-700/40 rounded-lg p-1.5 border border-brand-600/60"
            >
              <div className="flex items-center justify-center gap-1 mb-0.5">
                <span
                  className="w-1.5 h-1.5 rounded-full shrink-0"
                  style={{
                    background: drone.color ?? '#06b6d4',
                    boxShadow: `0 0 4px ${drone.color ?? '#06b6d4'}`,
                  }}
                />
                <span className="text-[9px] font-bold text-slate-300 truncate">
                  {drone.callsign ?? drone.name?.split('-')[0]}
                </span>
              </div>
              <div className="text-[10px] font-medium" style={{ color: drone.color ?? '#06b6d4' }}>
                {nwpT != null ? `${nwpT.toFixed(1)}\u00b0C` : '\u2014'}
              </div>
              {/* Per-model mini-bars */}
              {nMod > 0 && (
                <div className="mt-0.5 flex flex-col gap-px">
                  {Object.entries(models).slice(0, 4).map(([mid, md]) => (
                    <div key={mid} className="flex items-center gap-0.5 justify-between">
                      <span className="text-[8px] text-slate-600 w-8 text-left truncate">
                        {md.label?.split(' ')[0]}
                      </span>
                      <span className="text-[8px] text-slate-400">
                        {md.temp_c != null ? `${md.temp_c.toFixed(0)}\u00b0` : '\u2014'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {spread != null && (
                <div className="text-[8px] text-slate-600 mt-0.5">
                  &plusmn;{spread.toFixed(1)}&deg;
                </div>
              )}
              {bat != null && (
                <div className="mt-0.5 w-full h-0.5 bg-brand-600 rounded-full overflow-hidden">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${bat}%`,
                      background: bat > 60 ? '#34d399' : bat > 30 ? '#fbbf24' : '#f87171',
                    }}
                  />
                </div>
              )}
            </div>
          )
        })}
      </div>

      <div className="text-[9px] text-slate-600 text-right">
        Imagery &copy; NASA Blue Marble &middot; NWP &copy; Open-Meteo ECMWF IFS &middot; IDW network fusion
      </div>
    </div>
  )
}