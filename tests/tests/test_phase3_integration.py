import unittest
from unittest.mock import patch, MagicMock
from weather_ai.integrated_api import IntegratedAIAPI
import json

class TestPhase3Integration(unittest.TestCase):

    def setUp(self):
        # Mock the database session
        self.mock_db_session = MagicMock()

    @patch('weather_ai.integrated_api.DroneKafkaProducer')
    @patch('weather_ai.integrated_api.DroneRedisPublisher')
    @patch('weather_ai.integrated_api.WeatherPredictor')
    @patch('weather_ai.integrated_api.PredictionPersistence')
    @patch('weather_ai.integrated_api.CachingLayer')
    def test_predict_weather_publishes_messages(self, mock_cache, mock_persistence, mock_predictor, mock_redis_pub, mock_kafka_pub):
        # Arrange
        mock_kafka_instance = MagicMock()
        mock_redis_instance = MagicMock()
        mock_kafka_pub.return_value = mock_kafka_instance
        mock_redis_pub.return_value = mock_redis_instance

        mock_predictor_instance = MagicMock()
        mock_predictor.return_value = mock_predictor_instance
        
        forecast_data = {'predictions': [], 'confidence': 0.9}
        mock_predictor_instance.predict_weather.return_value = forecast_data

        mock_cache_instance = MagicMock()
        mock_cache.return_value = mock_cache_instance
        mock_cache_instance.get.return_value = None # No cache hit

        api = IntegratedAIAPI(db_session=self.mock_db_session)
        request = {
            "drone_id": 123,
            "current_weather": {},
            "forecast_hours": 6
        }

        # Act
        api.predict_weather_with_persistence(request)

        # Assert
        mock_kafka_instance.publish_weather_prediction.assert_called_once_with(forecast_data)
        mock_redis_instance.update_predictions_cache.assert_called_once_with(forecast_data)

    @patch('weather_ai.integrated_api.DroneKafkaProducer')
    @patch('weather_ai.integrated_api.DroneRedisPublisher')
    @patch('weather_ai.integrated_api.EnergyOptimizationEngine')
    @patch('weather_ai.integrated_api.PredictionPersistence')
    def test_optimize_energy_publishes_messages(self, mock_persistence, mock_energy_engine, mock_redis_pub, mock_kafka_pub):
        # Arrange
        mock_kafka_instance = MagicMock()
        mock_redis_instance = MagicMock()
        mock_kafka_pub.return_value = mock_kafka_instance
        mock_redis_pub.return_value = mock_redis_instance

        mock_engine_instance = MagicMock()
        mock_energy_engine.return_value = mock_engine_instance
        
        optimization_data = {'power_kW': 50, 'efficiency_score': 0.85}
        mock_engine_instance.optimize_drone_energy.return_value = optimization_data

        api = IntegratedAIAPI(db_session=self.mock_db_session)
        request = {
            "drone_id": 123,
            "telemetry": {},
            "region_id": "north"
        }

        # Act
        api.optimize_energy_with_persistence(request)

        # Assert
        mock_kafka_instance.publish_energy_forecast.assert_called_once_with(optimization_data)
        mock_redis_instance.update_energy_recommendations_cache.assert_called_once_with(optimization_data)

    @patch('weather_ai.integrated_api.DroneKafkaProducer')
    @patch('weather_ai.integrated_api.AnomalyDetector')
    @patch('weather_ai.integrated_api.PredictionPersistence')
    def test_detect_anomalies_publishes_messages(self, mock_persistence, mock_anomaly_detector, mock_kafka_pub):
        # Arrange
        mock_kafka_instance = MagicMock()
        mock_kafka_pub.return_value = mock_kafka_instance

        mock_detector_instance = MagicMock()
        mock_anomaly_detector.return_value = mock_detector_instance
        
        # Mock the namedtuple-like objects returned by the detector
        anomaly1 = MagicMock()
        anomaly1.anomaly_type = "high_temp"
        anomaly1.severity = 4
        anomaly1.description = "Test anomaly 1"
        anomaly1.affected_systems = ["battery"]
        
        anomaly2 = MagicMock()
        anomaly2.anomaly_type = "low_pressure"
        anomaly2.severity = 2
        anomaly2.description = "Test anomaly 2"
        anomaly2.affected_systems = ["sensor"]

        anomalies_data = [anomaly1, anomaly2]
        mock_detector_instance.detect_anomalies.return_value = anomalies_data

        api = IntegratedAIAPI(db_session=self.mock_db_session)
        request = {
            "drone_id": 123,
            "telemetry": {}
        }

        # Act
        api.detect_anomalies_with_persistence(request)

        # Assert
        # Only the high-severity anomaly should be published
        mock_kafka_instance.publish_anomaly.assert_called_once()
        call_args = mock_kafka_instance.publish_anomaly.call_args[0][0]
        self.assertEqual(call_args.get('severity'), 4)


if __name__ == '__main__':
    unittest.main()
