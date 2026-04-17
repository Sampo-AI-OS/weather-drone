/**
 * useDroneFeed — connects to the WebSocket bridge and maintains live state.
 *
 * Returns:
 *   weather      — latest drone:predictions:6h snapshot
 *   energy       — latest drone:energy:recommendations snapshot
 *   coordination — latest dres:drone_coordination snapshot
 *   anomalies    — last 20 anomaly events (newest first)
 *   connected    — boolean
 *   lastPing     — Date of last ping from server
 */
import { useEffect, useRef, useState } from 'react'

const WS_URL = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`
const MAX_ANOMALIES = 20
const RECONNECT_DELAY_MS = 3000

export function useDroneFeed() {
  const [weather, setWeather] = useState(null)
  const [energy, setEnergy] = useState(null)
  const [coordination, setCoordination] = useState(null)
  const [anomalies, setAnomalies] = useState([])
  const [fleet, setFleet] = useState(null)
  const [bias, setBias] = useState(null)
  const [solar, setSolar] = useState(null)
  const [accuracy, setAccuracy] = useState(null)
  const [spaceWeather, setSpaceWeather] = useState(null)
  const [coordAccuracy, setCoordAccuracy] = useState(null)
  const [spotPrice, setSpotPrice] = useState(null)
  const [intelligence, setIntelligence] = useState(null)
  const [priceForecast, setPriceForecast] = useState(null)
  const [connected, setConnected] = useState(false)
  const [lastPing, setLastPing] = useState(null)

  const wsRef = useRef(null)
  const reconnectTimer = useRef(null)

  useEffect(() => {
    let cancelled = false

    function connect() {
      if (cancelled) return
      const ws = new WebSocket(WS_URL)
      wsRef.current = ws

      ws.onopen = () => setConnected(true)

      ws.onmessage = ({ data }) => {
        let msg
        try { msg = JSON.parse(data) } catch { return }

        if (msg.type === 'ping') {
          setLastPing(new Date())
          return
        }
        if (msg.type === 'weather') {
          setWeather(msg.data ?? msg)
        } else if (msg.type === 'energy') {
          setEnergy(msg.data ?? msg)
        } else if (msg.type === 'coordination') {
          const d = msg.data ?? msg
          setCoordination(d)
          if (d.coord_accuracy) setCoordAccuracy(d.coord_accuracy)
        } else if (msg.type === 'anomaly') {
          const item = { ...(msg.data ?? msg), _ts: Date.now() }
          setAnomalies(prev => [item, ...prev].slice(0, MAX_ANOMALIES))
        } else if (msg.type === 'fleet') {
          setFleet(msg.data ?? msg)
        } else if (msg.type === 'bias') {
          setBias(msg.data ?? msg)
        } else if (msg.type === 'solar') {
          setSolar(msg.data ?? msg)
        } else if (msg.type === 'accuracy') {
          setAccuracy(msg.data ?? msg)
        } else if (msg.type === 'space_weather') {
          setSpaceWeather(msg.data ?? msg)
        } else if (msg.type === 'market') {
          setSpotPrice(msg.data ?? msg)
        } else if (msg.type === 'intelligence') {
          setIntelligence(msg.data ?? msg)
        } else if (msg.type === 'price_forecast') {
          setPriceForecast(msg.data ?? msg)
        } else if (msg.type === 'coord_accuracy') {
          setCoordAccuracy(msg.data ?? msg)
        }
      }

      ws.onclose = () => {
        setConnected(false)
        if (!cancelled) {
          reconnectTimer.current = setTimeout(connect, RECONNECT_DELAY_MS)
        }
      }

      ws.onerror = () => ws.close()
    }

    connect()
    return () => {
      cancelled = true
      clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [])

  return { weather, energy, coordination, coordAccuracy, anomalies, fleet, bias, solar, accuracy, spaceWeather, spotPrice, intelligence, priceForecast, connected, lastPing }
}
