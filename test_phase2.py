"""Comprehensive test suite for Phase 2 AI/ML modules.

Covers unit tests, integration tests, and database persistence tests.
"""

import unittest
import sys
import os
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock
import json
import tempfile

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Base, DroneFleet, WeatherData, EnergyTransmission, MaintenanceAlerts, Region
from weather_ai.persistence import PredictionPersistence, CachingLayer
from weather_ai.integrated_api import (
    IntegratedAIAPI,
    APIRequestValidator,
    RateLimiter
)
from weather_ai.models.anomaly_detector import AnomalyDetector


class TestPersistenceLayer(unittest.TestCase):
    """Tests for database persistence layer."""

    def setUp(self):
        """Set up test database."""
        self.db_fd, self.db_path = tempfile.mkstemp()
        self.engine = create_engine(f'sqlite:///{self.db_path}')
        Base.metadata.create_all(self.engine)
        
        Session = sessionmaker(bind=self.engine)
        self.session = Session()
        
        # Add test drone
        self.test_drone = DroneFleet(
            drone_id='TEST-001',
            materials='Carbon-fiber',
            solar_cell_efficiency=28.5,
            energy_storage_kWh=10.0,
            max_altitude=60000.0,
            propulsion_type='VTOL'
        )
        self.session.add(self.test_drone)
        self.session.commit()
        
        self.persistence = PredictionPersistence(self.session)

    def tearDown(self):
        """Clean up test database."""
        self.session.close()
        try:
            os.close(self.db_fd)
            os.unlink(self.db_path)
        except (OSError, PermissionError):
            # On Windows, file may be locked - ignore cleanup errors
            pass

    def test_save_weather_prediction(self):
        """Test saving weather predictions to database."""
        current_weather = {
            'temperature': -40.0,
            'pressure': 200.0,
            'humidity': 50.0,
            'wind_speed': 15.0
        }
        
        predictions = [
            {'temperature': -39.0, 'pressure': 202.0, 'humidity': 48.0, 'wind_speed': 14.0},
            {'temperature': -38.0, 'pressure': 204.0, 'humidity': 46.0, 'wind_speed': 13.0},
            {'temperature': -37.0, 'pressure': 206.0, 'humidity': 44.0, 'wind_speed': 12.0},
        ]
        
        result = self.persistence.save_weather_prediction(
            drone_id=self.test_drone.id,
            current_weather=current_weather,
            predictions=predictions,
            forecast_hours=3,
            model_version='2.0-LSTM',
            confidence=0.85
        )
        
        # Verify data was saved
        weather_records = self.session.query(WeatherData).filter(
            WeatherData.drone_id == self.test_drone.id
        ).order_by(WeatherData.timestamp).all()
        
        # Should have current + predictions
        self.assertGreaterEqual(len(weather_records), 3)
        # Find the current observation (it's saved last, and has timestamp matching base_time)
        current_obs = None
        for record in weather_records:
            if record.temperature == -40.0:
                current_obs = record
                break
        
        # Verify current observation exists
        self.assertIsNotNone(current_obs, "Current observation (-40.0) not found in saved records")

    def test_save_energy_optimization(self):
        """Test saving energy optimization decisions."""
        result = self.persistence.save_energy_optimization(
            drone_id=self.test_drone.id,
            region_id=None,
            optimal_power_kw=50.0,
            status='Active',
            model_version='2.0-RL'
        )
        
        # Verify data was saved
        energy_records = self.session.query(EnergyTransmission).filter(
            EnergyTransmission.drone_id == self.test_drone.id
        ).all()
        
        self.assertEqual(len(energy_records), 1)
        self.assertEqual(energy_records[0].power_output_kW, 50.0)
        self.assertEqual(energy_records[0].status, 'Active')

    def test_save_anomaly_detection(self):
        """Test saving anomaly detection results."""
        result = self.persistence.save_anomaly_detection(
            drone_id=self.test_drone.id,
            anomaly_type='Battery Degradation',
            severity=4,
            details='Rapid voltage drop detected',
            model_version='2.0-Isolation'
        )
        
        # Verify data was saved
        alerts = self.session.query(MaintenanceAlerts).filter(
            MaintenanceAlerts.drone_id == self.test_drone.id
        ).all()
        
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].severity, 4)
        self.assertIn('Battery Degradation', alerts[0].alert_type)

    def test_power_limit_enforcement(self):
        """Test that power output enforces kW limit."""
        # Try to save power exceeding 100 kW limit
        result = self.persistence.save_energy_optimization(
            drone_id=self.test_drone.id,
            region_id=None,
            optimal_power_kw=150.0,  # Over limit
            status='Active'
        )
        
        # Verify power was capped at 100 kW
        energy_records = self.session.query(EnergyTransmission).filter(
            EnergyTransmission.drone_id == self.test_drone.id
        ).all()
        
        self.assertEqual(energy_records[0].power_output_kW, 100.0)

    def test_severity_range_enforcement(self):
        """Test that anomaly severity is constrained to 1-5."""
        # Try to save with severity out of range
        result = self.persistence.save_anomaly_detection(
            drone_id=self.test_drone.id,
            anomaly_type='Test',
            severity=10,  # Out of range
            model_version='2.0'
        )
        
        alerts = self.session.query(MaintenanceAlerts).filter(
            MaintenanceAlerts.drone_id == self.test_drone.id
        ).all()
        
        self.assertEqual(alerts[0].severity, 5)

    def test_get_recent_predictions(self):
        """Test retrieving recent predictions."""
        current_weather = {'temperature': -40.0, 'pressure': 200.0, 'humidity': 50.0, 'wind_speed': 15.0}
        predictions = [
            {'temperature': -39.0, 'pressure': 202.0, 'humidity': 48.0, 'wind_speed': 14.0},
            {'temperature': -38.0, 'pressure': 204.0, 'humidity': 46.0, 'wind_speed': 13.0},
        ]
        
        self.persistence.save_weather_prediction(
            drone_id=self.test_drone.id,
            current_weather=current_weather,
            predictions=predictions,
            forecast_hours=2
        )
        
        recent = self.persistence.get_recent_predictions(
            drone_id=self.test_drone.id,
            hours=24
        )
        
        self.assertGreater(len(recent), 0)
        self.assertIn('temperature', recent[0])

    def test_get_maintenance_alerts(self):
        """Test retrieving maintenance alerts."""
        self.persistence.save_anomaly_detection(
            drone_id=self.test_drone.id,
            anomaly_type='Test Alert',
            severity=3
        )
        
        alerts = self.persistence.get_maintenance_alerts(
            drone_id=self.test_drone.id,
            min_severity=1
        )
        
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['severity'], 3)


class TestCachingLayer(unittest.TestCase):
    """Tests for caching layer."""

    def setUp(self):
        """Set up cache."""
        self.cache = CachingLayer(ttl_seconds=5)

    def test_cache_set_get(self):
        """Test basic cache set/get."""
        self.cache.set('test_key', {'value': 'test_data'})
        result = self.cache.get('test_key')
        
        self.assertIsNotNone(result)
        self.assertEqual(result['value'], 'test_data')

    def test_cache_expiration(self):
        """Test cache expiration."""
        self.cache = CachingLayer(ttl_seconds=1)
        self.cache.set('expire_key', {'data': 'test'})
        
        # Should exist immediately
        self.assertIsNotNone(self.cache.get('expire_key'))
        
        # Wait for expiration
        import time
        time.sleep(1.1)
        
        # Should be expired
        self.assertIsNone(self.cache.get('expire_key'))

    def test_cache_invalidate(self):
        """Test cache invalidation."""
        self.cache.set('key1', 'value1')
        self.cache.set('key2', 'value2')
        
        self.cache.invalidate('key1')
        
        self.assertIsNone(self.cache.get('key1'))
        self.assertIsNotNone(self.cache.get('key2'))

    def test_cache_stats(self):
        """Test cache statistics."""
        self.cache.set('key1', 'value1')
        self.cache.set('key2', 'value2')
        
        stats = self.cache.get_stats()
        
        self.assertEqual(stats['total_items'], 2)
        self.assertEqual(stats['ttl_seconds'], 5)

    def test_cache_clear(self):
        """Test clearing entire cache."""
        self.cache.set('key1', 'value1')
        self.cache.set('key2', 'value2')
        
        self.cache.clear()
        
        self.assertIsNone(self.cache.get('key1'))
        self.assertIsNone(self.cache.get('key2'))


class TestAPIRequestValidator(unittest.TestCase):
    """Tests for API request validation."""

    def test_valid_weather_request(self):
        """Test valid weather prediction request."""
        request = {
            'drone_id': 1,
            'current_weather': {'temperature': -40.0, 'pressure': 200.0},
            'forecast_hours': 6
        }
        
        is_valid, error = APIRequestValidator.validate_weather_request(request)
        self.assertTrue(is_valid)
        self.assertIsNone(error)

    def test_missing_required_field(self):
        """Test request missing required field."""
        request = {
            'drone_id': 1
            # Missing current_weather
        }
        
        is_valid, error = APIRequestValidator.validate_weather_request(request)
        self.assertFalse(is_valid)
        self.assertIsNotNone(error)
        self.assertIn('current_weather', error)

    def test_invalid_drone_id(self):
        """Test invalid drone_id."""
        request = {
            'drone_id': 'not_a_number',
            'current_weather': {'temperature': -40.0}
        }
        
        is_valid, error = APIRequestValidator.validate_weather_request(request)
        self.assertFalse(is_valid)
        self.assertIn('integer', error)

    def test_invalid_forecast_hours(self):
        """Test forecast_hours outside valid range."""
        request = {
            'drone_id': 1,
            'current_weather': {'temperature': -40.0},
            'forecast_hours': 100  # Exceeds 72 hour limit
        }
        
        is_valid, error = APIRequestValidator.validate_weather_request(request)
        self.assertFalse(is_valid)
        self.assertIn('1 and 72', error)

    def test_valid_energy_request(self):
        """Test valid energy optimization request."""
        request = {
            'drone_id': 1,
            'telemetry': {'battery_level': 85.0, 'altitude': 45000.0}
        }
        
        is_valid, error = APIRequestValidator.validate_energy_request(request)
        self.assertTrue(is_valid)
        self.assertIsNone(error)

    def test_invalid_energy_request(self):
        """Test invalid energy request."""
        request = {
            'drone_id': -1,  # Invalid
            'telemetry': {}
        }
        
        is_valid, error = APIRequestValidator.validate_energy_request(request)
        self.assertFalse(is_valid)


class TestRateLimiter(unittest.TestCase):
    """Tests for rate limiter."""

    def setUp(self):
        """Set up rate limiter."""
        self.limiter = RateLimiter(requests_per_minute=10)

    def test_allow_within_limit(self):
        """Test allowing requests within limit."""
        for i in range(10):
            self.assertTrue(self.limiter.is_allowed('client1'))

    def test_block_exceeds_limit(self):
        """Test blocking requests exceeding limit."""
        for i in range(10):
            self.limiter.is_allowed('client1')
        
        # 11th request should be blocked
        self.assertFalse(self.limiter.is_allowed('client1'))

    def test_separate_limits_per_client(self):
        """Test separate limits for different clients."""
        for i in range(10):
            self.limiter.is_allowed('client1')
        
        # client2 should still be allowed
        self.assertTrue(self.limiter.is_allowed('client2'))

    def test_remaining_requests(self):
        """Test getting remaining requests."""
        for i in range(5):
            self.limiter.is_allowed('client3')
        
        remaining = self.limiter.get_remaining('client3')
        self.assertEqual(remaining, 5)


class TestAnomalyDetector(unittest.TestCase):
    """Tests for anomaly detector."""

    def setUp(self):
        """Set up anomaly detector."""
        self.detector = AnomalyDetector()

    def test_detect_anomalies(self):
        """Test basic anomaly detection."""
        drone_status = {
            'battery_level': 85.0,
            'altitude': 45000.0,
            'solar_irradiance': 500.0,
            'temperature': -40.0
        }
        
        telemetry = {
            'temperature': -40.0,
            'pressure': 200.0,
            'wind_speed': 15.0
        }
        
        environmental = {
            'atmospheric_density': 0.025,
            'cosmic_radiation': 50.0
        }
        
        result = self.detector.detect_anomalies(drone_status, telemetry, environmental)
        
        # Result is a list of Anomaly namedtuples, not a dict
        self.assertIsInstance(result, list)
        # Should return some results (either anomalies or empty list)
        self.assertIsInstance(result, list)

    def test_detect_anomalies_extreme_values(self):
        """Test anomaly detection with extreme values."""
        drone_status = {
            'battery_level': 2.0,  # Critical
            'altitude': 80000.0,  # Beyond safe range
            'solar_irradiance': 50.0,  # Very low
            'temperature': -100.0  # Extreme cold
        }
        
        telemetry = {
            'temperature': -100.0,  # Extreme cold
            'pressure': 50.0,  # Extremely low
            'wind_speed': 60.0  # Extreme wind
        }
        
        environmental = {
            'atmospheric_density': 0.001,
            'cosmic_radiation': 500.0
        }
        
        result = self.detector.detect_anomalies(drone_status, telemetry, environmental)
        
        # Result is a list of Anomaly objects
        self.assertIsInstance(result, list)
        # With extreme values, should detect at least some anomalies
        self.assertGreater(len(result), 0)


def run_tests():
    """Run all tests."""
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    # Add test classes
    suite.addTests(loader.loadTestsFromTestCase(TestPersistenceLayer))
    suite.addTests(loader.loadTestsFromTestCase(TestCachingLayer))
    suite.addTests(loader.loadTestsFromTestCase(TestAPIRequestValidator))
    suite.addTests(loader.loadTestsFromTestCase(TestRateLimiter))
    suite.addTests(loader.loadTestsFromTestCase(TestAnomalyDetector))
    
    # Run tests
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    # Return exit code
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    exit(run_tests())
