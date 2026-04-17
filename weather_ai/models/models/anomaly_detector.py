"""Anomaly Detection for Predictive Maintenance.

This module implements machine learning-based anomaly detection
to predict maintenance needs before failures occur.
"""

import numpy as np
from typing import Dict, List, Tuple
from dataclasses import dataclass
from collections import deque
import warnings
warnings.filterwarnings('ignore')

try:
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False


@dataclass
class Anomaly:
    """Detected anomaly."""
    drone_id: int
    anomaly_type: str
    severity: int  # 1-5
    description: str
    affected_systems: List[str]
    recommended_action: str


class AnomalyDetector:
    """Machine learning-based anomaly detection."""
    
    def __init__(self, window_size: int = 24):
        """
        Initialize anomaly detector.
        
        Args:
            window_size: Number of timesteps for sliding window analysis
        """
        self.window_size = window_size
        self.model = IsolationForest(contamination=0.1) if SKLEARN_AVAILABLE else None
        self.scaler = StandardScaler() if SKLEARN_AVAILABLE else None
        self.is_trained = False
        
        # Thresholds for different failure modes
        self.thresholds = {
            'battery_degradation': 0.8,  # Capacity below 80% of nominal
            'solar_efficiency_drop': 0.85,  # Below 85% of nominal
            'thermal_runaway': 60.0,  # Temperature above 60°C
            'pressure_anomaly': (150, 200),  # hPa range
            'wind_damage_risk': 30.0,  # m/s wind speed
        }
        
        # History buffers for trend analysis
        self.history = {
            'battery': deque(maxlen=window_size),
            'temperature': deque(maxlen=window_size),
            'efficiency': deque(maxlen=window_size),
            'pressure': deque(maxlen=window_size),
        }
    
    def update_history(self, telemetry: Dict) -> None:
        """Update history with new telemetry."""
        self.history['battery'].append(telemetry.get('battery_percent', 80))
        self.history['temperature'].append(telemetry.get('temperature', 0))
        self.history['efficiency'].append(telemetry.get('efficiency', 0.85))
        self.history['pressure'].append(telemetry.get('pressure', 180))
    
    def detect_battery_degradation(self, drone_status: Dict) -> Anomaly:
        """Detect battery degradation."""
        battery = drone_status.get('battery_percent', 100)
        nominal_capacity = drone_status.get('battery_nominal_kWh', 10.0)
        current_capacity = (battery / 100) * nominal_capacity
        
        if battery < 20:
            severity = 5
            description = "Battery critically low"
            recommended_action = "LAND IMMEDIATELY"
        elif battery < 50:
            severity = 4
            description = "Battery very low"
            recommended_action = "Reduce power, prepare to land"
        elif battery < 80:
            severity = 2
            description = "Battery below optimal"
            recommended_action = "Monitor charging, reduce power"
        else:
            return None  # No anomaly
        
        return Anomaly(
            drone_id=drone_status.get('drone_id', 0),
            anomaly_type='battery_degradation',
            severity=severity,
            description=description,
            affected_systems=['power_system', 'flight_control'],
            recommended_action=recommended_action
        )
    
    def detect_solar_efficiency_drop(self, drone_status: Dict, 
                                     environmental: Dict) -> Anomaly:
        """Detect solar cell efficiency degradation."""
        current_efficiency = drone_status.get('solar_efficiency', 28.5)
        nominal_efficiency = 28.5
        drop_percent = (nominal_efficiency - current_efficiency) / nominal_efficiency
        
        if drop_percent > 0.15:  # >15% drop
            severity = 3 if drop_percent > 0.25 else 2
            description = f"Solar efficiency dropped {drop_percent*100:.1f}%"
            recommended_action = "Schedule solar panel cleaning/replacement"
            
            return Anomaly(
                drone_id=drone_status.get('drone_id', 0),
                anomaly_type='solar_efficiency_drop',
                severity=severity,
                description=description,
                affected_systems=['power_system', 'charging'],
                recommended_action=recommended_action
            )
        
        return None
    
    def detect_thermal_anomaly(self, drone_status: Dict) -> Anomaly:
        """Detect temperature anomalies."""
        temperature = drone_status.get('temperature', -45)
        altitude = drone_status.get('altitude', 40000)
        
        # Expected temperature for altitude (roughly -6.5°C per km)
        expected_temp = 15 - (altitude / 1000) * 6.5
        temp_deviation = abs(temperature - expected_temp)
        
        if temperature > 60:
            severity = 5
            description = "Thermal runaway risk!"
            recommended_action = "EMERGENCY DESCENT"
        elif temp_deviation > 10:
            severity = 3
            description = f"Temperature anomaly: {temperature}°C (expected {expected_temp:.1f}°C)"
            recommended_action = "Check thermal management systems"
        elif temp_deviation > 5:
            severity = 2
            description = "Temperature slightly off"
            recommended_action = "Monitor temperature trends"
        else:
            return None
        
        return Anomaly(
            drone_id=drone_status.get('drone_id', 0),
            anomaly_type='thermal_anomaly',
            severity=severity,
            description=description,
            affected_systems=['thermal_mgmt', 'power_electronics', 'battery'],
            recommended_action=recommended_action
        )
    
    def detect_pressure_anomaly(self, telemetry: Dict) -> Anomaly:
        """Detect atmospheric pressure anomalies."""
        pressure = telemetry.get('pressure', 180)
        min_p, max_p = self.thresholds['pressure_anomaly']
        
        if pressure < min_p:
            severity = 3
            description = f"Pressure below safe range: {pressure} hPa"
            recommended_action = "Descend to safer altitude"
        elif pressure > max_p:
            severity = 2
            description = f"Pressure above expected: {pressure} hPa"
            recommended_action = "Monitor pressure, check altimeter"
        else:
            return None
        
        return Anomaly(
            drone_id=telemetry.get('drone_id', 0),
            anomaly_type='pressure_anomaly',
            severity=severity,
            description=description,
            affected_systems=['altimetry', 'pressure_sensor'],
            recommended_action=recommended_action
        )
    
    def detect_wind_damage_risk(self, environmental: Dict) -> Anomaly:
        """Detect high wind damage risk."""
        wind_speed = environmental.get('wind_speed', 0)
        wind_direction = environmental.get('wind_direction', 0)
        
        if wind_speed > 30:
            severity = 5
            description = "Extreme wind - structural damage risk"
            recommended_action = "IMMEDIATE DESCENT"
        elif wind_speed > 25:
            severity = 4
            description = "High wind - prepare for emergency descent"
            recommended_action = "Reduce altitude, stabilize"
        elif wind_speed > 20:
            severity = 2
            description = "Moderate wind detected"
            recommended_action = "Monitor wind, adjust course if needed"
        else:
            return None
        
        return Anomaly(
            drone_id=environmental.get('drone_id', 0),
            anomaly_type='wind_damage_risk',
            severity=severity,
            description=description,
            affected_systems=['structure', 'aerodynamics', 'flight_control'],
            recommended_action=recommended_action
        )
    
    def detect_anomalies(self, drone_status: Dict, telemetry: Dict,
                        environmental: Dict, sensitivity: str = 'medium') -> List[Anomaly]:
        """
        Detect all anomalies for a drone.
        
        Args:
            drone_status: Drone hardware/status data
            telemetry: Flight telemetry data
            environmental: Weather/environmental data
            sensitivity: 'low', 'medium', 'high'
            
        Returns:
            List of detected anomalies
        """
        anomalies = []
        
        # Adjust thresholds based on sensitivity
        multiplier = {'low': 1.3, 'medium': 1.0, 'high': 0.7}[sensitivity]
        
        # Update history
        self.update_history({**drone_status, **telemetry})
        
        # Run detectors
        battery_anom = self.detect_battery_degradation(drone_status)
        if battery_anom:
            anomalies.append(battery_anom)
        
        solar_anom = self.detect_solar_efficiency_drop(drone_status, environmental)
        if solar_anom:
            anomalies.append(solar_anom)
        
        thermal_anom = self.detect_thermal_anomaly(drone_status)
        if thermal_anom:
            anomalies.append(thermal_anom)
        
        pressure_anom = self.detect_pressure_anomaly(telemetry)
        if pressure_anom:
            anomalies.append(pressure_anom)
        
        wind_anom = self.detect_wind_damage_risk(environmental)
        if wind_anom:
            anomalies.append(wind_anom)
        
        # Check trend-based anomalies
        trend_anomalies = self._detect_trend_anomalies(sensitivity)
        anomalies.extend(trend_anomalies)
        
        return anomalies
    
    def _detect_trend_anomalies(self, sensitivity: str) -> List[Anomaly]:
        """Detect anomalies based on trends in data."""
        anomalies = []
        
        # Check battery degradation trend
        if len(self.history['battery']) >= self.window_size:
            battery_trend = np.polyfit(range(len(self.history['battery'])), 
                                       list(self.history['battery']), 1)[0]
            
            if battery_trend < -0.5:  # Rapid battery drain
                anomalies.append(Anomaly(
                    drone_id=0,
                    anomaly_type='battery_drain_rate_high',
                    severity=3,
                    description=f"Battery draining {abs(battery_trend):.2f}%/hour",
                    affected_systems=['power_system'],
                    recommended_action='Investigate power leaks'
                ))
        
        return anomalies
    
    def train_model(self, training_data: np.ndarray) -> None:
        """
        Train isolation forest on normal operational data.
        
        Args:
            training_data: Normal operating samples (n_samples, n_features)
        """
        if not SKLEARN_AVAILABLE:
            print("scikit-learn required for model training")
            return
        
        # Normalize data
        training_normalized = self.scaler.fit_transform(training_data)
        
        # Train model
        self.model.fit(training_normalized)
        self.is_trained = True
        print(f"✓ Anomaly detection model trained on {len(training_data)} samples")
    
    def predict_anomaly_score(self, features: np.ndarray) -> float:
        """
        Get anomaly score (-1 for anomaly, 1 for normal).
        
        Args:
            features: Feature vector
            
        Returns:
            Anomaly score (-1 to 1)
        """
        if not self.is_trained or self.model is None:
            return 1.0  # Normal if model not trained
        
        features_normalized = self.scaler.transform(features.reshape(1, -1))
        score = self.model.decision_function(features_normalized)[0]
        return float(score)


class MaintenancePlanner:
    """Plan maintenance based on detected anomalies."""
    
    def __init__(self):
        """Initialize maintenance planner."""
        self.detector = AnomalyDetector()
        self.maintenance_history = []
    
    def plan_maintenance(self, anomalies: List[Anomaly]) -> Dict:
        """
        Create maintenance plan based on anomalies.
        
        Args:
            anomalies: List of detected anomalies
            
        Returns:
            Maintenance plan dictionary
        """
        critical_actions = [a for a in anomalies if a.severity >= 4]
        warning_actions = [a for a in anomalies if 2 <= a.severity < 4]
        
        plan = {
            'critical_tasks': [],
            'scheduled_maintenance': [],
            'monitoring_required': []
        }
        
        for anomaly in critical_actions:
            plan['critical_tasks'].append({
                'drone_id': anomaly.drone_id,
                'action': anomaly.recommended_action,
                'priority': 'URGENT',
                'systems': anomaly.affected_systems
            })
        
        for anomaly in warning_actions:
            plan['scheduled_maintenance'].append({
                'drone_id': anomaly.drone_id,
                'task': anomaly.description,
                'timeline': '24-48 hours',
                'systems': anomaly.affected_systems
            })
        
        if anomalies:
            plan['monitoring_required'] = True
        
        return plan


if __name__ == "__main__":
    print("Anomaly Detection Module")
    print("=" * 50)
    
    detector = AnomalyDetector()
    
    # Sample data
    drone_status = {
        'drone_id': 1,
        'battery_percent': 45,
        'temperature': -48.0,
        'efficiency': 0.82,
        'altitude': 42000
    }
    
    telemetry = {
        'pressure': 175,
        'temperature': -48.0,
    }
    
    environmental = {
        'wind_speed': 22.5,
        'wind_direction': 180,
    }
    
    print("\nDetecting anomalies...")
    anomalies = detector.detect_anomalies(drone_status, telemetry, environmental, sensitivity='medium')
    
    print(f"\n✓ Detected {len(anomalies)} anomalies:")
    for anom in anomalies:
        print(f"\n  [{anom.severity}/5] {anom.anomaly_type}")
        print(f"    Description: {anom.description}")
        print(f"    Action: {anom.recommended_action}")
    
    # Plan maintenance
    planner = MaintenancePlanner()
    plan = planner.plan_maintenance(anomalies)
    print("\n✓ Maintenance Plan:")
    print(f"  Critical Tasks: {len(plan['critical_tasks'])}")
    print(f"  Scheduled Maintenance: {len(plan['scheduled_maintenance'])}")
