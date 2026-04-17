from sqlalchemy import (
    Column,
    Integer,
    Float,
    String,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class AIModel(Base):
    """Placeholder for AI models used by drones."""
    __tablename__ = 'ai_models'
    id = Column(Integer, primary_key=True)
    model_name = Column(String(100), nullable=False, unique=True)
    version = Column(String(20))

class Region(Base):
    """Placeholder for geographical regions for energy transmission."""
    __tablename__ = 'regions'
    id = Column(Integer, primary_key=True)
    region_name = Column(String(100), nullable=False, unique=True)
    coordinates = Column(String(100)) # E.g., "lat,lon"

class DroneFleet(Base):
    __tablename__ = 'drone_fleet'
    __table_args__ = (
        CheckConstraint('max_altitude BETWEEN 15000 AND 60000', name='altitude_range_check'),
        UniqueConstraint('drone_id', name='uq_drone_id')
    )

    id = Column(Integer, primary_key=True)
    drone_id = Column(String(50), nullable=False)
    materials = Column(String(200))
    solar_cell_efficiency = Column(Float)
    energy_storage_kWh = Column(Float)
    max_altitude = Column(Float)
    propulsion_type = Column(String(50))

    # Relationships
    ai_model_id = Column(Integer, ForeignKey('ai_models.id'))
    ai_model = relationship("AIModel")
    weather_sensors = relationship("WeatherSensor", back_populates="drone")
    energy_transmissions = relationship("EnergyTransmission", back_populates="drone")
    maintenance_alerts = relationship("MaintenanceAlerts", back_populates="drone")

class WeatherSensor(Base):
    __tablename__ = 'weather_sensors'

    id = Column(Integer, primary_key=True)
    drone_id = Column(Integer, ForeignKey('drone_fleet.id'), nullable=False)
    sensor_type = Column(String(50))
    data_rate = Column(Float)  # Mbps

    drone = relationship("DroneFleet", back_populates="weather_sensors")

class EnergyTransmission(Base):
    __tablename__ = 'energy_transmission'
    __table_args__ = (
        CheckConstraint('power_output_kW <= 100', name='power_output_limit'),
    )

    id = Column(Integer, primary_key=True)
    drone_id = Column(Integer, ForeignKey('drone_fleet.id'), nullable=False)
    region_id = Column(Integer, ForeignKey('regions.id'))
    power_output_kW = Column(Float)
    status = Column(String(20))

    drone = relationship("DroneFleet", back_populates="energy_transmissions")
    region = relationship("Region")

class MaintenanceAlerts(Base):
    __tablename__ = 'maintenance_alerts'
    __table_args__ = (
        CheckConstraint('severity BETWEEN 1 AND 5', name='severity_range_check'),
    )

    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, nullable=False)
    drone_id = Column(Integer, ForeignKey('drone_fleet.id'), nullable=False)
    alert_type = Column(String(50))
    severity = Column(Integer)  # 1-5 scale

    drone = relationship("DroneFleet", back_populates="maintenance_alerts")


class FlightLog(Base):
    """Operational flight logs for drone telemetry tracking."""
    __tablename__ = 'flight_logs'

    id = Column(Integer, primary_key=True)
    drone_id = Column(Integer, ForeignKey('drone_fleet.id'), nullable=False)
    flight_start = Column(DateTime, nullable=False)
    flight_end = Column(DateTime)
    altitude = Column(Float)
    solar_irradiance = Column(Float)  # W/m²
    battery_level = Column(Float)  # Percentage
    status = Column(String(20))  # "Active", "Completed", "Failed"

    drone = relationship("DroneFleet")


class WeatherData(Base):
    """Time-series weather data from drone sensors."""
    __tablename__ = 'weather_data'

    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, nullable=False)
    drone_id = Column(Integer, ForeignKey('drone_fleet.id'), nullable=False)
    temperature = Column(Float)  # Celsius
    pressure = Column(Float)  # hPa
    humidity = Column(Float)  # Percentage
    wind_speed = Column(Float)  # m/s
    wind_direction = Column(Float)  # Degrees
    thermal_image_data = Column(String(500))  # Path to stored thermal image

    drone = relationship("DroneFleet")