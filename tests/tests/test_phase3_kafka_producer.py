import unittest
from unittest.mock import patch, MagicMock
from weather_ai.kafka_producer import DroneKafkaProducer
import json


class TestDroneKafkaProducer(unittest.TestCase):

    def _make_producer(self, mock_kp):
        """Helper: wire mock KafkaProducer instance and return DroneKafkaProducer."""
        mock_instance = MagicMock()
        mock_kp.return_value = mock_instance
        producer = DroneKafkaProducer()
        # Inject mock even when KAFKA_AVAILABLE was False at import time
        producer._producer = mock_instance
        producer._no_op = False
        return producer, mock_instance

    @patch('weather_ai.kafka_producer.KafkaProducer')
    def test_publish_weather_prediction(self, mock_kp):
        producer, mock_instance = self._make_producer(mock_kp)
        forecast = {
            "cloud_6h": [10, 20],
            "cloud_24h": [10, 20, 30, 40],
            "temp_24h": [25, 26, 27, 28],
            "confidence": 0.9,
        }

        producer.publish_weather_prediction(forecast)

        mock_instance.send.assert_called_once()
        topic = mock_instance.send.call_args[0][0]
        raw = mock_instance.send.call_args[1]['value']
        msg = json.loads(raw)

        self.assertEqual(topic, "drone_weather_predictions")
        self.assertIn("timestamp", msg)
        self.assertAlmostEqual(msg["confidence"], 0.9)
        self.assertIn("cloud_coverage_6h", msg)

    @patch('weather_ai.kafka_producer.KafkaProducer')
    def test_publish_energy_forecast(self, mock_kp):
        producer, mock_instance = self._make_producer(mock_kp)
        allocation = {
            "charge_rate": 15.5,
            "action": "charge",
            "confidence": 0.88,
        }

        producer.publish_energy_forecast(allocation)

        mock_instance.send.assert_called_once()
        topic = mock_instance.send.call_args[0][0]
        raw = mock_instance.send.call_args[1]['value']
        msg = json.loads(raw)

        self.assertEqual(topic, "drone_energy_forecasts")
        self.assertIn("timestamp", msg)
        self.assertEqual(msg["recommended_action"], "charge")
        self.assertAlmostEqual(msg["confidence"], 0.88)

    @patch('weather_ai.kafka_producer.KafkaProducer')
    def test_publish_anomaly(self, mock_kp):
        producer, mock_instance = self._make_producer(mock_kp)
        anomaly = {
            "id": "anomaly-123",
            "type": "sensor_drift",
            "severity": 4,
        }

        producer.publish_anomaly(anomaly)

        mock_instance.send.assert_called_once()
        topic = mock_instance.send.call_args[0][0]
        raw = mock_instance.send.call_args[1]['value']
        msg = json.loads(raw)

        self.assertEqual(topic, "drone_anomalies")
        self.assertIn("timestamp", msg)
        self.assertEqual(msg["severity"], 4)
        self.assertEqual(msg["anomaly_id"], "anomaly-123")


if __name__ == '__main__':
    unittest.main()
