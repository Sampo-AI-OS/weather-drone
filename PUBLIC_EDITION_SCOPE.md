# Public Edition Scope

This repository is a curated public edition of the Weather Drone atmospheric
intelligence platform. It demonstrates the core system architecture and
live-data pipeline.

## What Is Included

- Full drone network simulation (`weather_ai/drone_network.py`) — 5 HAPS nodes,
  4 NWP model fusion (ECMWF IFS, NOAA GFS, DWD ICON, CAN GEM), IDW spatial
  interpolation
- WebSocket bridge and real-time data pipeline (`weather_ai/websocket_bridge.py`)
- ENTSO-E spot price client (`weather_ai/entso_client.py`)
- Space weather layer — NOAA SWPC Kp index, solar wind, X-ray flux
  (`weather_ai/space_weather_client.py`)
- NWP forecast verifier with bias tracking per model
  (`weather_ai/forecast_verifier.py`)
- Kafka producer for event streaming (`weather_ai/kafka_producer.py`)
- Fingrid solar integration (`weather_ai/fingrid_solar.py`)
- Full React dashboard — 3D WebGL globe, 4 analysis tabs, 19 panel components
  (`drone-dashboard/`)
- Main runner with full 60-second cycle (`drone_runner.py`)
- Docker Compose runtime (`docker-compose.yml`)
- Database schema, Kafka schema, setup scripts and tests

## What Is Not Included

The following components are retained privately as proprietary intellectual
property:

- **Energy price fundamentals model** — merit order inference engine,
  fundamental price estimator, and rolling ML training pipeline. This is the
  core energy market intelligence layer.
- **Online bias correction engine** — adaptive per-model bias tracker with
  Bayesian update logic.
- **Coordination verifier** — reinforcement learning critic agent for drone
  network action evaluation.

The public edition runs fully without these components. The dashboard energy
intelligence panel operates with a simplified price signal when the
fundamentals model is absent.

## Data Sources Used

All external data sources in this repository are publicly accessible:

| Source | Data | License |
|--------|------|---------|
| Open-Meteo | NWP model output (ECMWF IFS, NOAA GFS, DWD ICON, CAN GEM) | CC BY 4.0 |
| ENTSO-E Transparency Platform | Nordic spot prices | Registration required, free |
| NOAA SWPC | Space weather (Kp, solar wind) | Public domain |
| FMI WFS | Finnish ground observations | CC BY 4.0 |
| GloFAS | Flood probability | Copernicus Open Access |
| Fingrid | Finnish solar generation data | CC BY 4.0 |
