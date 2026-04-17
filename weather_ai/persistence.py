"""Database persistence layer for AI predictions.

Handles storing LSTM predictions, RL optimization decisions, and anomaly
detection results into the SQLAlchemy ORM models.
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session
from models import (
    WeatherData,
    EnergyTransmission,
    MaintenanceAlerts,
    DroneFleet,
    Region
)


class PredictionPersistence:
    """Handles persistence of AI model predictions to database."""

    def __init__(self, db_session: Session):
        """Initialize persistence layer.
        
        Args:
            db_session: SQLAlchemy session for database operations
        """
        self.session = db_session

    def save_weather_prediction(
        self,
        drone_id: int,
        current_weather: Dict[str, float],
        predictions: List[Dict[str, float]],
        forecast_hours: int,
        model_version: str = "2.0-LSTM",
        confidence: float = 0.85
    ) -> Optional[int]:
        """Save LSTM weather predictions to database.
        
        Args:
            drone_id: ID of the drone
            current_weather: Current weather conditions
            predictions: List of predicted weather dicts
            forecast_hours: Number of hours forecast
            model_version: Version of the model used
            confidence: Confidence score (0-1)
            
        Returns:
            ID of last saved prediction or None if error
        """
        try:
            # Get drone to verify it exists
            drone = self.session.query(DroneFleet).filter(
                DroneFleet.id == drone_id
            ).first()
            
            if not drone:
                print(f"Error: Drone {drone_id} not found")
                return None

            last_id = None
            base_time = datetime.now()

            # Save each prediction as a WeatherData record
            for i, pred in enumerate(predictions):
                if not isinstance(pred, dict):
                    continue

                weather_record = WeatherData(
                    timestamp=base_time + timedelta(hours=i),
                    drone_id=drone_id,
                    temperature=float(pred.get('temperature', 0.0)),
                    pressure=float(pred.get('pressure', 0.0)),
                    humidity=float(pred.get('humidity', 0.0)),
                    wind_speed=float(pred.get('wind_speed', 0.0)),
                    wind_direction=float(pred.get('wind_direction', 0.0)),
                    thermal_image_data=f"LSTM_PRED_v{model_version}_conf{confidence:.2f}"
                )
                
                self.session.add(weather_record)
                last_id = None  # Will be set after flush

            # Save current weather as reference point
            current_record = WeatherData(
                timestamp=base_time,
                drone_id=drone_id,
                temperature=float(current_weather.get('temperature', 0.0)),
                pressure=float(current_weather.get('pressure', 0.0)),
                humidity=float(current_weather.get('humidity', 0.0)),
                wind_speed=float(current_weather.get('wind_speed', 0.0)),
                wind_direction=0.0,
                thermal_image_data=f"CURRENT_OBS_v{model_version}"
            )
            
            self.session.add(current_record)
            self.session.commit()
            
            print(f"[OK] Saved weather predictions for drone {drone_id}")
            return last_id

        except Exception as e:
            self.session.rollback()
            print(f"[ERROR] Error saving weather predictions: {str(e)}")
            return None

    def save_energy_optimization(
        self,
        drone_id: int,
        region_id: Optional[int],
        optimal_power_kw: float,
        status: str = "Active",
        model_version: str = "2.0-RL"
    ) -> Optional[int]:
        """Save RL energy optimization decision to database.
        
        Args:
            drone_id: ID of the drone
            region_id: Region where energy is transmitted
            optimal_power_kw: Optimized power output in kW
            status: Energy transmission status
            model_version: Version of RL model
            
        Returns:
            ID of saved energy transmission record or None
        """
        try:
            # Validate drone exists
            drone = self.session.query(DroneFleet).filter(
                DroneFleet.id == drone_id
            ).first()
            
            if not drone:
                print(f"Error: Drone {drone_id} not found")
                return None

            # Ensure power is within limits (≤100 kW)
            safe_power = min(float(optimal_power_kw), 100.0)
            safe_power = max(safe_power, 0.0)

            energy_record = EnergyTransmission(
                drone_id=drone_id,
                region_id=region_id,
                power_output_kW=safe_power,
                status=status
            )
            
            self.session.add(energy_record)
            self.session.commit()
            
            record_id = energy_record.id
            print(f"[OK] Saved energy optimization (ID: {record_id}) for drone {drone_id}: {safe_power:.1f} kW")
            return record_id

        except Exception as e:
            self.session.rollback()
            print(f"[ERROR] Error saving energy optimization: {str(e)}")
            return None

    def save_anomaly_detection(
        self,
        drone_id: int,
        anomaly_type: str,
        severity: int,
        details: str = "",
        model_version: str = "2.0-Isolation"
    ) -> Optional[int]:
        """Save anomaly detection result as maintenance alert.
        
        Args:
            drone_id: ID of the drone
            anomaly_type: Type of anomaly detected
            severity: Severity level (1-5)
            details: Additional details about the anomaly
            model_version: Version of anomaly detector
            
        Returns:
            ID of maintenance alert or None
        """
        try:
            # Validate drone exists
            drone = self.session.query(DroneFleet).filter(
                DroneFleet.id == drone_id
            ).first()
            
            if not drone:
                print(f"Error: Drone {drone_id} not found")
                return None

            # Enforce severity range 1-5
            safe_severity = max(1, min(int(severity), 5))

            alert = MaintenanceAlerts(
                timestamp=datetime.now(),
                drone_id=drone_id,
                alert_type=f"{anomaly_type} (Model: {model_version})",
                severity=safe_severity
            )
            
            self.session.add(alert)
            self.session.commit()
            
            alert_id = alert.id
            severity_level = "CRITICAL" if safe_severity >= 4 else "WARNING" if safe_severity >= 3 else "INFO"
            print(f"[{severity_level}] Saved anomaly alert (ID: {alert_id}) for drone {drone_id}: {anomaly_type} (Severity: {safe_severity})")
            return alert_id

        except Exception as e:
            self.session.rollback()
            print(f"[ERROR] Error saving anomaly detection: {str(e)}")
            return None

    def get_recent_predictions(
        self,
        drone_id: int,
        hours: int = 24
    ) -> List[Dict[str, Any]]:
        """Retrieve recent weather predictions for a drone.
        
        Args:
            drone_id: ID of the drone
            hours: Number of hours back to query
            
        Returns:
            List of recent weather predictions
        """
        try:
            cutoff_time = datetime.now() - timedelta(hours=hours)
            
            records = self.session.query(WeatherData).filter(
                WeatherData.drone_id == drone_id,
                WeatherData.timestamp >= cutoff_time
            ).order_by(WeatherData.timestamp.desc()).limit(100).all()
            
            predictions = []
            for record in records:
                predictions.append({
                    'timestamp': record.timestamp.isoformat(),
                    'temperature': record.temperature,
                    'pressure': record.pressure,
                    'humidity': record.humidity,
                    'wind_speed': record.wind_speed,
                    'wind_direction': record.wind_direction
                })
            
            return predictions

        except Exception as e:
            print(f"✗ Error retrieving predictions: {str(e)}")
            return []

    def get_energy_optimization_history(
        self,
        drone_id: int,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Retrieve energy optimization history for a drone.
        
        Args:
            drone_id: ID of the drone
            limit: Maximum number of records to return
            
        Returns:
            List of energy optimization decisions
        """
        try:
            records = self.session.query(EnergyTransmission).filter(
                EnergyTransmission.drone_id == drone_id
            ).order_by(EnergyTransmission.id.desc()).limit(limit).all()
            
            history = []
            for record in records:
                history.append({
                    'id': record.id,
                    'power_output_kW': record.power_output_kW,
                    'status': record.status,
                    'region_id': record.region_id
                })
            
            return history

        except Exception as e:
            print(f"✗ Error retrieving energy history: {str(e)}")
            return []

    def get_maintenance_alerts(
        self,
        drone_id: int,
        min_severity: int = 1,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Retrieve maintenance alerts for a drone.
        
        Args:
            drone_id: ID of the drone
            min_severity: Minimum severity level to return (1-5)
            limit: Maximum number of records to return
            
        Returns:
            List of maintenance alerts
        """
        try:
            records = self.session.query(MaintenanceAlerts).filter(
                MaintenanceAlerts.drone_id == drone_id,
                MaintenanceAlerts.severity >= min_severity
            ).order_by(MaintenanceAlerts.timestamp.desc()).limit(limit).all()
            
            alerts = []
            for record in records:
                alerts.append({
                    'id': record.id,
                    'timestamp': record.timestamp.isoformat(),
                    'alert_type': record.alert_type,
                    'severity': record.severity
                })
            
            return alerts

        except Exception as e:
            print(f"✗ Error retrieving alerts: {str(e)}")
            return []

    def bulk_save_predictions(
        self,
        drone_predictions: Dict[int, Dict[str, Any]]
    ) -> Dict[str, int]:
        """Bulk save predictions for multiple drones.
        
        Args:
            drone_predictions: Dict mapping drone_id to prediction data
            
        Returns:
            Dict with save counts per drone
        """
        results = {}
        
        for drone_id, pred_data in drone_predictions.items():
            try:
                weather = pred_data.get('current_weather', {})
                predictions = pred_data.get('predictions', [])
                model_version = pred_data.get('model_version', '2.0')
                confidence = pred_data.get('confidence', 0.85)
                
                result = self.save_weather_prediction(
                    drone_id=drone_id,
                    current_weather=weather,
                    predictions=predictions,
                    forecast_hours=len(predictions),
                    model_version=model_version,
                    confidence=confidence
                )
                
                results[f"drone_{drone_id}"] = result if result else 0
                
            except Exception as e:
                print(f"✗ Error bulk saving for drone {drone_id}: {str(e)}")
                results[f"drone_{drone_id}"] = 0
        
        return results


class CachingLayer:
    """In-memory caching for frequently accessed predictions."""

    def __init__(self, ttl_seconds: int = 300):
        """Initialize caching layer.
        
        Args:
            ttl_seconds: Time-to-live for cached items in seconds
        """
        self.cache = {}
        self.ttl = ttl_seconds
        self.timestamps = {}

    def get(self, key: str) -> Optional[Any]:
        """Retrieve item from cache if not expired.
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if not found/expired
        """
        if key not in self.cache:
            return None

        timestamp = self.timestamps.get(key)
        if timestamp and (datetime.now() - timestamp).total_seconds() > self.ttl:
            del self.cache[key]
            del self.timestamps[key]
            return None

        return self.cache[key]

    def set(self, key: str, value: Any) -> None:
        """Store item in cache.
        
        Args:
            key: Cache key
            value: Value to cache
        """
        self.cache[key] = value
        self.timestamps[key] = datetime.now()

    def invalidate(self, key: str) -> None:
        """Remove item from cache.
        
        Args:
            key: Cache key to remove
        """
        if key in self.cache:
            del self.cache[key]
            del self.timestamps[key]

    def clear(self) -> None:
        """Clear entire cache."""
        self.cache.clear()
        self.timestamps.clear()

    def get_stats(self) -> Dict[str, int]:
        """Get cache statistics.
        
        Returns:
            Dict with cache size and expiration info
        """
        expired = sum(
            1 for key in list(self.cache.keys())
            if key in self.timestamps and
            (datetime.now() - self.timestamps[key]).total_seconds() > self.ttl
        )
        
        return {
            'total_items': len(self.cache),
            'expired_items': expired,
            'ttl_seconds': self.ttl
        }
