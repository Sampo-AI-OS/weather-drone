{
  "drone_weather_predictions": {
    "timestamp": "ISO8601",
    "cloud_coverage_6h": [0-100%, 0-100%, ...],
    "cloud_coverage_24h": [0-100%, ...],
    "temperature_24h": [float, ...],
    "humidity_24h": [float, ...],
    "wind_speed_24h": [float, ...],
    "wind_direction_24h": [int, ...],
    "pressure_24h": [float, ...],
    "confidence": 0.0-1.0,
    "drone_location": {"lat": float, "lon": float, "altitude_km": float},
    "anomalies": [
      {
        "type": "storm_warning|extreme_temp|high_wind",
        "severity": 1-5,
        "affected_hours": [1, 2, 3],
        "recommendation": "string"
      }
    ]
  },
  
  "drone_energy_forecasts": {
    "timestamp": "ISO8601",
    "optimal_battery_charge_rate": float,
    "optimal_battery_discharge_rate": float,
    "recommended_action": "charge|discharge|idle",
    "energy_availability_24h": [float, ...],
    "confidence": 0.0-1.0,
    "battery_level_forecast_24h": [float, ...]
  },
  
  "drone_anomalies": {
    "timestamp": "ISO8601",
    "anomaly_id": "string",
    "type": "hardware_failure|sensor_drift|communication_loss",
    "severity": 1-5,
    "component": "string",
    "affected_hours": [int, ...],
    "recommendation": "land|reduce_altitude|return_home|continue",
    "impact_on_prediction_confidence": 0.0-1.0
  }
}
