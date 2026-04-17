import unittest
from unittest.mock import patch, MagicMock
from weather_ai.redis_publisher import DroneRedisPublisher
import json


def _make_publisher(mock_redis_lib):
    """Helper: configure mock pipeline and inject into a connected publisher."""
    mock_client   = MagicMock()
    mock_pipeline = MagicMock()
    mock_client.pipeline.return_value = mock_pipeline
    mock_redis_lib.from_url.return_value = mock_client

    publisher = DroneRedisPublisher()
    publisher._client    = mock_client
    publisher._connected = True
    return publisher, mock_client, mock_pipeline


class TestDroneRedisPublisher(unittest.TestCase):

    @patch('weather_ai.redis_publisher.redis')
    def test_update_predictions_cache(self, mock_redis_lib):
        publisher, _, mock_pipeline = _make_publisher(mock_redis_lib)
        forecast = {"cloud_6h": [10, 20], "confidence": 0.95}

        publisher.update_predictions_cache(forecast)

        # Pipeline should have been used: setex + publish
        mock_pipeline.setex.assert_called_once()
        key, ttl, raw = mock_pipeline.setex.call_args[0]
        data = json.loads(raw)

        self.assertEqual(key, "drone:predictions:6h")
        self.assertEqual(ttl, 360)
        self.assertIn("timestamp", data)
        self.assertAlmostEqual(data["confidence"], 0.95)
        self.assertIn("cloud_coverage_6h", data)

    @patch('weather_ai.redis_publisher.redis')
    def test_update_energy_recommendations_cache(self, mock_redis_lib):
        publisher, _, mock_pipeline = _make_publisher(mock_redis_lib)
        allocation = {"charge_rate": 20.0, "action": "discharge", "confidence": 0.78}

        publisher.update_energy_recommendations_cache(allocation)

        mock_pipeline.setex.assert_called_once()
        key, ttl, raw = mock_pipeline.setex.call_args[0]
        data = json.loads(raw)

        self.assertEqual(key, "drone:energy:recommendations")
        self.assertEqual(ttl, 60)
        self.assertIn("timestamp", data)
        self.assertEqual(data["action"], "discharge")
        self.assertAlmostEqual(data["confidence"], 0.78)

    @patch('weather_ai.redis_publisher.redis')
    def test_update_coordination_status(self, mock_redis_lib):
        publisher, mock_client, mock_pipeline = _make_publisher(mock_redis_lib)
        status = {
            "observation": "clear_sky",
            "planned_action": "charge_battery",
            "combined_confidence": 0.99,
        }

        publisher.update_coordination_status(status)

        # coordination uses _setex directly (no pipeline)
        mock_client.setex.assert_called_once()
        key, ttl, raw = mock_client.setex.call_args[0]
        data = json.loads(raw)

        self.assertEqual(key, "dres:drone_coordination")
        self.assertEqual(ttl, 600)
        self.assertIn("timestamp", data)
        self.assertEqual(data["status"], "coordinated")


if __name__ == '__main__':
    unittest.main()
