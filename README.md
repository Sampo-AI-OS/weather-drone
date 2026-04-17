# Weather Drone — Atmospheric Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?logo=fastapi&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7+-DC382D?logo=redis&logoColor=white)
![Kafka](https://img.shields.io/badge/Kafka-3+-231F20?logo=apachekafka&logoColor=white)
![React](https://img.shields.io/badge/React-18+-61DAFB?logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

A real-time atmospheric monitoring and energy market intelligence system
simulating a high-altitude pseudo-satellite (HAPS) drone fleet over
Northern Europe.

Five virtual drone nodes at stratospheric altitudes (15–25 km) across
Helsinki, Svalbard, Reykjavik, Moscow, and Bergen independently pull live
atmospheric readings every 60 seconds from four global NWP models. The system
fuses 20 simultaneous observations per cycle into a single confidence-weighted
consensus forecast using inverse distance weighting — the same spatial
interpolation method used by operational meteorological services.

The platform extends into energy market analysis: Nordic spot prices respond
measurably to real-time solar irradiance, wind output, and temperature-driven
demand. This correlation becomes a live signal layer feeding an energy
intelligence dashboard.

This repository is a curated public edition of a solution developed within [Sampo AI OS](https://github.com/Sampo-AI-OS) — an autonomous multi-agent AI operating system. See [PUBLIC_EDITION_SCOPE.md](PUBLIC_EDITION_SCOPE.md) for what is included and what proprietary components are intentionally excluded.

---

## Interface Snapshot

![Observatory — 5-node drone network over Northern Europe, IDW consensus, live feed](media/dashboard-observatory.png)

![Drones — HAPS-W1 stratospheric platform technical schematic](media/dashboard-drones.png)

---

## Architecture

```
5 drone nodes × 4 NWP models = 20 observations/cycle (60s)
        ↓
  IDW spatial fusion → Helsinki consensus forecast
        ↓
  Redis pub/sub → WebSocket bridge → React dashboard
        ↓
  ENTSO-E spot price ← energy market layer → merit order analysis
```

**Stack:** Python · FastAPI · Redis · Kafka · TensorFlow · React · Docker

---

## Drone Fleet

| Node | Callsign | Location | Altitude |
|------|----------|----------|----------|
| 1 | HEL-α | Helsinki 60.17°N 24.94°E | 20 km |
| 2 | SVL-β | Svalbard 78.22°N 15.63°E | 25 km |
| 3 | REY-γ | Reykjavik 64.14°N -21.90°E | 22 km |
| 4 | MSK-δ | Moscow 55.76°N 37.62°E | 18 km |
| 5 | BRG-ε | Bergen 60.39°N 5.32°E | 21 km |

Network topology: (HEL–BRG), (HEL–MSK), (HEL–SVL), (BRG–REY), (SVL–BRG)

---

## NWP Models

| Model | Provider | Resolution |
|-------|----------|------------|
| ECMWF IFS | European Centre for Medium-Range Weather Forecasts | ~9 km |
| NOAA GFS | NOAA National Centers for Environmental Prediction | ~13 km |
| DWD ICON | Deutscher Wetterdienst | ~13 km |
| CAN GEM | Environment and Climate Change Canada | ~15 km |

Model skill is tracked live with per-model MAE/RMSE/bias scores validated
against FMI Kaisaniemi ground truth (ECMWF best: MAE ≈ 1.54°C).

---

## Dashboard Tabs

| Tab | Panels |
|-----|--------|
| **Observatory** | 3D WebGL globe, fleet status, weather, multi-model comparison |
| **Science** | NWP accuracy, bias tracking, flood risk, space weather |
| **Energy** | Spot price 24h, energy intelligence (merit order), Finland 2000–2024 history |
| **Ops** | Drone coordination, coordination accuracy, anomaly detection |

---

## Data Sources

| Source | Data | Access |
|--------|------|--------|
| Open-Meteo | ECMWF IFS, GFS, ICON, GEM model output | Free, no key |
| ENTSO-E | Nordic electricity spot prices | Free registration |
| NOAA SWPC | Space weather — Kp index, solar wind, X-ray flux | Public domain |
| FMI WFS | Finnish ground observations | Free, no key |
| GloFAS | Flood probability | Free, no key |
| Fingrid | Finnish solar generation | Free, CC BY 4.0 |

---

## Quick Start

### Prerequisites

- Python 3.10+
- Docker Desktop (for Redis and Kafka)
- Node.js 18+ (for the React dashboard)
- ENTSO-E API key (register at https://transparency.entsoe.eu — free, 1–3 days)

### 1. Clone and configure

```bash
git clone https://github.com/Sampo-AI-OS/weather-drone.git
cd weather-drone
cp .env.example .env
# Edit .env and add your ENTSO_API_KEY
```

### 2. Start infrastructure

```bash
docker-compose up -d
```

### 3. Python backend

```bash
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt

# Start WebSocket bridge
python -m uvicorn weather_ai.websocket_bridge:app --host 0.0.0.0 --port 8010

# Start drone runner (new terminal)
python drone_runner.py
```

### 4. React dashboard

```bash
cd drone-dashboard
npm install
npm run dev
# Opens at http://localhost:5173
```

See [QUICKSTART.md](QUICKSTART.md) for port configuration and
[QUICK_REFERENCE.md](QUICK_REFERENCE.md) for Redis key reference.

---

## Key Components

```
weather_ai/
  drone_network.py          — 5-node fleet, 4-model IDW fusion
  websocket_bridge.py       — FastAPI WebSocket, Redis → browser
  entso_client.py           — ENTSO-E XML parser, spot price cache
  space_weather_client.py   — NOAA SWPC live space weather
  forecast_verifier.py      — NWP skill scorer (MAE/RMSE/bias)
  kafka_producer.py         — Kafka event streaming
  satellite_weather_client.py — Open-Meteo 4-model client
  fingrid_solar.py          — Fingrid solar generation API
  persistence.py            — SQLite forecast archive
  integrated_api.py         — Unified data access layer

drone-dashboard/src/
  App.jsx                   — 4-tab layout, WebSocket state management
  components/
    DroneMapPanel.jsx        — Three.js WebGL 3D globe
    EnergyIntelPanel.jsx     — Merit order diagnostics, speculation index
    SpotPricePanel.jsx       — 24h ENTSO-E spot price chart
    FinlandEnergyHistoryPanel.jsx — 2000–2024 energy mix analysis
    SpaceWeatherPanel.jsx    — NOAA SWPC solar storm risk
    AccuracyPanel.jsx        — Per-model NWP skill curves
    CoordinationPanel.jsx    — Drone action coordination
    ... (19 panels total)
```

---

## License

Apache License 2.0 — see [LICENSE](LICENSE).

This is a public edition. Some proprietary components are excluded.
See [PUBLIC_EDITION_SCOPE.md](PUBLIC_EDITION_SCOPE.md) for details.
