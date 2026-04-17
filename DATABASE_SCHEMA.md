# Database Schema Diagram

## High-Altitude Renewable Energy Drone System

### Entity-Relationship Diagram (Textual)

```
┌─────────────────────────────────────────────────────────────────┐
│                         DATABASE SCHEMA                         │
└─────────────────────────────────────────────────────────────────┘

                              AIModel
                           ┌──────────┐
                           │  Models  │
                           ├──────────┤
                           │ id (PK)  │
                           │ name     │
                           │ version  │
                           └────┬─────┘
                                │
                                │ FK
                                │
              ┌─────────────────▼──────────────────┐
              │          DroneFleet (Core)         │
              ├──────────────────────────────────┤
              │ id (PK)                          │
              │ drone_id (UNIQUE)                │
              │ materials                        │
              │ solar_cell_efficiency            │
              │ energy_storage_kWh               │
              │ max_altitude (CHECK 15K-60K) ✓  │
              │ propulsion_type                  │
              │ ai_model_id (FK)                 │
              └─┬──────────────────────────────┬─┘
                │                              │
       ┌────────┴────────────┐        ┌───────┴──────────┐
       │ 1:N Relationships   │        │ 1:N Relationships│
       │ (backref="drone")   │        │ (backref="drone")│
       │                     │        │                  │
       ▼                     ▼        ▼                  ▼

  ┌────────────────┐  ┌──────────────────────────────────┐
  │ WeatherSensor  │  │    EnergyTransmission            │
  ├────────────────┤  ├──────────────────────────────────┤
  │ id (PK)        │  │ id (PK)                          │
  │ drone_id (FK)  │  │ drone_id (FK)                    │
  │ sensor_type    │  │ region_id (FK)                   │
  │ data_rate      │  │ power_output_kW                  │
  └────────────────┘  │ status                           │
                      │ (CHECK power_output_kW <= 100)✓ │
                      └──────────────────────────────────┘
                      │
                      │ FK
                      │
       ┌──────────────▼──────────────┐
       │        Region               │
       ├──────────────────────────────┤
       │ id (PK)                      │
       │ region_name (UNIQUE)         │
       │ coordinates                  │
       └──────────────────────────────┘

  ┌──────────────────────┐  ┌──────────────────────────────┐
  │ MaintenanceAlerts    │  │     FlightLog                │
  ├──────────────────────┤  ├──────────────────────────────┤
  │ id (PK)              │  │ id (PK)                      │
  │ timestamp            │  │ drone_id (FK)                │
  │ drone_id (FK)        │  │ flight_start                 │
  │ alert_type           │  │ flight_end                   │
  │ severity             │  │ altitude                     │
  │ (CHECK severity 1-5)✓│  │ solar_irradiance             │
  └──────────────────────┘  │ battery_level                │
       │                     │ status                       │
       │ 1:N relationship    └──────────────────────────────┘
       │
       └────────────────────┐
                            │
  ┌─────────────────────────▼──────────────────┐
  │         WeatherData (Time-Series)          │
  ├────────────────────────────────────────────┤
  │ id (PK)                                    │
  │ timestamp (INDEX for time-series)          │
  │ drone_id (FK)                              │
  │ temperature (°C)                           │
  │ pressure (hPa)                             │
  │ humidity (%)                               │
  │ wind_speed (m/s)                           │
  │ wind_direction (degrees)                   │
  │ thermal_image_data (path)                  │
  └────────────────────────────────────────────┘
```

---

## Table Relationships

### Many-to-One (N:1)
- **DroneFleet** → **AIModel** (each drone uses one AI model)
- **WeatherSensor** → **DroneFleet** (multiple sensors per drone)
- **EnergyTransmission** → **DroneFleet** (multiple energy streams per drone)
- **EnergyTransmission** → **Region** (transmissions to regions)
- **MaintenanceAlerts** → **DroneFleet** (multiple alerts per drone)
- **FlightLog** → **DroneFleet** (multiple flights per drone)
- **WeatherData** → **DroneFleet** (time-series data per drone)

### Primary Keys
- All tables use `id` as primary key (except MaintenanceAlerts which uses `timestamp`)

### Foreign Keys (Referential Integrity)
```
WeatherSensor.drone_id → DroneFleet.id
EnergyTransmission.drone_id → DroneFleet.id
EnergyTransmission.region_id → Region.id
MaintenanceAlerts.drone_id → DroneFleet.id
FlightLog.drone_id → DroneFleet.id
WeatherData.drone_id → DroneFleet.id
DroneFleet.ai_model_id → AIModel.id
```

---

## Database Constraints

### Check Constraints (✓ = Enforced)

1. **altitude_range_check** ✓
   ```sql
   max_altitude BETWEEN 15000 AND 60000
   ```
   Ensures drones operate in stratospheric range

2. **power_output_limit** ✓
   ```sql
   power_output_kW <= 100
   ```
   Prevents ionospheric disruption

3. **severity_range_check** ✓
   ```sql
   severity BETWEEN 1 AND 5
   ```
   Maintains alert severity scale

### Unique Constraints

1. **drone_id** (UNIQUE)
   ```sql
   drone_id VARCHAR(50) UNIQUE
   ```

2. **ai_model_name** (UNIQUE via SQLAlchemy)
   ```sql
   model_name VARCHAR(100) UNIQUE
   ```

3. **region_name** (UNIQUE via SQLAlchemy)
   ```sql
   region_name VARCHAR(100) UNIQUE
   ```

---

## Sample Data Distribution

### Drones
```
DRONE-001-ALPHA
  ├── Materials: GFRP-titanium-aluminum
  ├── Solar Efficiency: 28.5%
  ├── Energy Storage: 10.0 kWh
  └── Max Altitude: 45,000 m

DRONE-002-BETA
  ├── Materials: Carbon-fiber composite
  ├── Solar Efficiency: 27.0%
  ├── Energy Storage: 12.0 kWh
  └── Max Altitude: 50,000 m
```

### Regions
```
Northern Europe (65.5°N, 18.5°W)
Tropical Africa (0.0°, 20.0°E)
```

### Energy Transmission
```
Drone 1 → Northern Europe: 45 kW (Active)
Drone 2 → Tropical Africa: 50 kW (Active)
Total: 95 kW
```

### Sensors
```
Drone 1: Thermal + Barometric (100 Mbps)
Drone 2: Thermal + LiDAR + Optical (150 Mbps)
```

### Alerts
```
Drone 1: Battery degradation (Severity 2)
Drone 2: Solar cell efficiency drop (Severity 3)
```

---

## Indexing Strategy

### Recommended Indexes (for production)

```sql
-- Time-series optimization
CREATE INDEX idx_weather_data_drone_timestamp 
ON weather_data (drone_id, timestamp DESC);

-- Alert queries
CREATE INDEX idx_maintenance_alerts_drone_severity 
ON maintenance_alerts (drone_id, severity);

-- Flight queries
CREATE INDEX idx_flight_logs_drone_status 
ON flight_logs (drone_id, status);

-- Energy transmission queries
CREATE INDEX idx_energy_transmission_region 
ON energy_transmission (region_id, status);
```

### For PostgreSQL Hypertable Partitioning (Phase 2)

```sql
-- Partition weather_data by time and drone
CREATE TABLE weather_data_2025_01 PARTITION OF weather_data
FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');

-- BRIN index for time-series
CREATE INDEX idx_weather_data_brin 
ON weather_data USING BRIN (timestamp);
```

---

## Query Examples

### Get all drones with their sensors
```python
drones = session.query(DroneFleet).all()
for drone in drones:
    print(f"{drone.drone_id}: {drone.weather_sensors}")
```

### Get active energy transmissions
```python
active_tx = session.query(EnergyTransmission)\
    .filter_by(status="Active").all()
```

### Get recent weather data (last 24 hours)
```python
from datetime import datetime, timedelta

recent = session.query(WeatherData)\
    .filter(WeatherData.timestamp >= 
            datetime.now() - timedelta(hours=24))\
    .order_by(WeatherData.timestamp.desc()).all()
```

### Get high-severity alerts
```python
critical = session.query(MaintenanceAlerts)\
    .filter(MaintenanceAlerts.severity >= 3).all()
```

---

## Migration Path (PostgreSQL)

For production deployment, migrate from SQLite:

```bash
# 1. Export SQLite data
sqlite3 drone_system.db ".dump" > dump.sql

# 2. Create PostgreSQL database
createdb high_alt_drone

# 3. Run Alembic migrations
alembic upgrade head

# 4. Import data (with transformations as needed)
```

---

**Last Updated**: December 9, 2025  
**Version**: 1.0.0  
**Database Engine**: SQLite (dev) / PostgreSQL (prod)
