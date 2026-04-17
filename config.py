"""Configuration settings for the High-Altitude Renewable Energy Drone System."""

import os
from pathlib import Path

# Project root directory
PROJECT_ROOT = Path(__file__).parent

# Database Configuration
DATABASE_CONFIG = {
    "development": "sqlite:///./drone_system.db",
    "production": "postgresql://user:password@localhost/high_alt_drone",
    "testing": "sqlite:///:memory:"
}

# Current environment
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
DATABASE_URL = DATABASE_CONFIG.get(ENVIRONMENT, DATABASE_CONFIG["development"])

# Drone System Parameters
DRONE_SYSTEM_CONFIG = {
    "min_altitude_m": 15000,
    "max_altitude_m": 60000,
    "max_power_output_kW": 100,
    "solar_cell_efficiency_max": 28.5,
    "energy_storage_capacity_kWh": 12.0,
    "microwave_frequency_GHz": 2.45,
    "microwave_max_power_kW": 50,
}

# Weather Sensor Configuration
SENSOR_CONFIG = {
    "thermal_resolution_K": 0.05,
    "lidar_range_m": 5000,
    "barometric_precision_Pa": 1.0,
    "data_logging_interval_seconds": 10,
}

# API Configuration
API_CONFIG = {
    "host": "0.0.0.0",
    "port": 8000,
    "debug": ENVIRONMENT == "development",
    "log_level": "INFO" if ENVIRONMENT == "production" else "DEBUG",
}

# Maintenance Alert Thresholds
MAINTENANCE_CONFIG = {
    "battery_degradation_threshold_percent": 85,
    "solar_efficiency_drop_threshold_percent": 15,
    "temperature_warning_celsius": 60,
    "critical_alert_threshold": 4,
}

# Logging Configuration
LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "DEBUG",
            "formatter": "standard",
            "stream": "ext://sys.stdout",
        },
        "file": {
            "class": "logging.FileHandler",
            "level": "DEBUG",
            "formatter": "standard",
            "filename": str(PROJECT_ROOT / "drone_system.log"),
        },
    },
    "root": {
        "level": "DEBUG",
        "handlers": ["console", "file"],
    },
}

# Feature Flags
FEATURES = {
    "enable_ai_prediction": True,
    "enable_energy_optimization": True,
    "enable_predictive_maintenance": True,
    "enable_geospatial_tracking": False,  # Requires PostGIS
}

if __name__ == "__main__":
    print("High-Altitude Renewable Energy Drone System - Configuration")
    print(f"Environment: {ENVIRONMENT}")
    print(f"Database URL: {DATABASE_URL}")
    print(f"Project Root: {PROJECT_ROOT}")
