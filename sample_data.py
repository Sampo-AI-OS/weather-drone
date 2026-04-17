"""Sample data generator for testing the drone system."""

from datetime import datetime, timedelta
from database import SessionLocal, init_db
from models import (
    DroneFleet, WeatherSensor, EnergyTransmission, MaintenanceAlerts,
    FlightLog, WeatherData, AIModel, Region
)


def generate_sample_data():
    """Generate sample data for the High-Altitude Renewable Energy Drone system."""
    
    session = SessionLocal()
    
    try:
        # Create AI Models
        ai_model_1 = AIModel(
            model_name="Weather-LSTM-v1",
            version="1.0.0"
        )
        ai_model_2 = AIModel(
            model_name="Energy-RL-Optimizer-v2",
            version="2.1.0"
        )
        session.add_all([ai_model_1, ai_model_2])
        session.commit()
        
        # Create Regions
        region_1 = Region(
            region_name="Northern Europe",
            coordinates="65.5,-18.5"
        )
        region_2 = Region(
            region_name="Tropical Africa",
            coordinates="0.0,20.0"
        )
        session.add_all([region_1, region_2])
        session.commit()
        
        # Create Drone Fleet
        drone_1 = DroneFleet(
            drone_id="DRONE-001-ALPHA",
            materials="GFRP-titanium-aluminum",
            solar_cell_efficiency=28.5,
            energy_storage_kWh=10.0,
            max_altitude=45000.0,
            propulsion_type="VTOL solar-electric",
            ai_model_id=ai_model_1.id
        )
        
        drone_2 = DroneFleet(
            drone_id="DRONE-002-BETA",
            materials="Carbon-fiber composite",
            solar_cell_efficiency=27.0,
            energy_storage_kWh=12.0,
            max_altitude=50000.0,
            propulsion_type="VTOL solar-electric",
            ai_model_id=ai_model_2.id
        )
        
        session.add_all([drone_1, drone_2])
        session.commit()
        
        # Create Weather Sensors
        sensor_1 = WeatherSensor(
            drone_id=drone_1.id,
            sensor_type="Thermal, Barometric",
            data_rate=100.0
        )
        
        sensor_2 = WeatherSensor(
            drone_id=drone_2.id,
            sensor_type="Thermal, LiDAR, Optical",
            data_rate=150.0
        )
        
        session.add_all([sensor_1, sensor_2])
        session.commit()
        
        # Create Energy Transmissions
        energy_tx_1 = EnergyTransmission(
            drone_id=drone_1.id,
            region_id=region_1.id,
            power_output_kW=45.0,
            status="Active"
        )
        
        energy_tx_2 = EnergyTransmission(
            drone_id=drone_2.id,
            region_id=region_2.id,
            power_output_kW=50.0,
            status="Active"
        )
        
        session.add_all([energy_tx_1, energy_tx_2])
        session.commit()
        
        # Create Maintenance Alerts
        alert_1 = MaintenanceAlerts(
            timestamp=datetime.now(),
            drone_id=drone_1.id,
            alert_type="Battery degradation detected",
            severity=2
        )
        
        alert_2 = MaintenanceAlerts(
            timestamp=datetime.now(),
            drone_id=drone_2.id,
            alert_type="Solar cell efficiency drop",
            severity=3
        )
        
        session.add_all([alert_1, alert_2])
        session.commit()
        
        # Create Flight Logs
        now = datetime.now()
        flight_1 = FlightLog(
            drone_id=drone_1.id,
            flight_start=now - timedelta(hours=2),
            flight_end=now,
            altitude=40000.0,
            solar_irradiance=850.0,
            battery_level=75.5,
            status="Completed"
        )
        
        flight_2 = FlightLog(
            drone_id=drone_2.id,
            flight_start=now - timedelta(hours=1),
            flight_end=None,
            altitude=45000.0,
            solar_irradiance=920.0,
            battery_level=88.2,
            status="Active"
        )
        
        session.add_all([flight_1, flight_2])
        session.commit()
        
        # Create Weather Data
        weather_1 = WeatherData(
            timestamp=now,
            drone_id=drone_1.id,
            temperature=-45.2,
            pressure=180.5,
            humidity=12.0,
            wind_speed=18.5,
            wind_direction=270.0,
            thermal_image_data="/images/thermal_drone1_001.jpg"
        )
        
        weather_2 = WeatherData(
            timestamp=now,
            drone_id=drone_2.id,
            temperature=22.5,
            pressure=800.0,
            humidity=65.0,
            wind_speed=5.2,
            wind_direction=90.0,
            thermal_image_data="/images/thermal_drone2_001.jpg"
        )
        
        session.add_all([weather_1, weather_2])
        session.commit()
        
        print("✓ Sample data generated successfully!")
        print(f"  - {session.query(DroneFleet).count()} drones created")
        print(f"  - {session.query(WeatherSensor).count()} sensors created")
        print(f"  - {session.query(EnergyTransmission).count()} energy transmissions created")
        print(f"  - {session.query(MaintenanceAlerts).count()} alerts created")
        print(f"  - {session.query(FlightLog).count()} flight logs created")
        print(f"  - {session.query(WeatherData).count()} weather data entries created")
        
    except Exception as e:
        session.rollback()
        print(f"✗ Error generating sample data: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    print("Initializing database...")
    init_db()
    print("Generating sample data...\n")
    generate_sample_data()
