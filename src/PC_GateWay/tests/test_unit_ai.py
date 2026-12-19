import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.controller import AIController
from app.ai.feature_extractor import (
    calc_absolute_humidity,
    calc_dew_point,
    calc_paddy_emc,
    extract_features,
)
from app.ai.predictor import MoldPredictor
from app.ai.state_cache import StateCache
from app.models.telemetry import GrainTelemetry, OutdoorTelemetry


class TestFeatureExtractor(unittest.TestCase):
    def test_physics_formulas_bounds_and_order(self):
        dp = calc_dew_point(30.0, 75.0)
        self.assertGreater(dp, 20.0)
        self.assertLess(dp, 30.0)

        ah_dry = calc_absolute_humidity(25.0, 45.0)
        ah_wet = calc_absolute_humidity(32.0, 85.0)
        self.assertGreater(ah_wet, ah_dry)

        emc_dry = calc_paddy_emc(25.0, 50.0)
        emc_wet = calc_paddy_emc(32.0, 88.0)
        self.assertGreater(emc_wet, emc_dry)
        self.assertGreaterEqual(emc_dry, 5.0)
        self.assertLessEqual(emc_wet, 30.0)

    def test_extract_features_length(self):
        vec = extract_features(30.0, 70.0, 31.5, 450.0, 0.1)
        self.assertEqual(len(vec), 8)
        self.assertEqual(vec[0], 30.0)
        self.assertEqual(vec[1], 70.0)
        self.assertEqual(vec[2], 31.5)
        self.assertEqual(vec[3], 450.0)
        self.assertAlmostEqual(vec[5], 1.5, places=4)
        self.assertEqual(vec[7], 0.1)


class TestStateCache(unittest.TestCase):
    def test_ds18b20_fault_fallback_and_temp_rate(self):
        cache = StateCache(window_size=5)
        cache.update(
            "grain-01",
            "2026-12-17T10:00:00Z",
            {"temperature": 29.0, "humidity": 60.0, "temperature_object": -127.0},
        )
        state = cache.get_grain_state("grain-01")
        self.assertEqual(state["temperature_object"], 29.0)

        cache.update(
            "grain-01",
            "2026-12-17T10:02:00Z",
            {"temperature": 29.0, "humidity": 60.0, "temperature_object": 31.0},
        )
        self.assertAlmostEqual(cache.get_temp_rate_per_min("grain-01"), 1.0, places=3)

    def test_simulation_override_and_reset(self):
        cache = StateCache()
        cache.update(
            "grain-01",
            "2026-12-17T10:00:00Z",
            {"temperature": 27.0, "humidity": 55.0, "temperature_object": 27.5},
        )
        cache.set_simulation("grain-01", {"humidity": 90.0, "temp_rate": 0.5})
        self.assertTrue(cache.is_simulated("grain-01"))
        self.assertEqual(cache.get_grain_state("grain-01")["humidity"], 90.0)
        self.assertEqual(cache.get_temp_rate_per_min("grain-01"), 0.5)

        cache.set_simulation("grain-01", None)
        self.assertFalse(cache.is_simulated("grain-01"))
        self.assertEqual(cache.get_grain_state("grain-01")["humidity"], 55.0)

    def test_outdoor_update(self):
        cache = StateCache()
        cache.update(
            "outdoor-01",
            "2026-12-17T10:00:00Z",
            {"temperature_out": 26.0, "humidity_out": 50.0},
        )
        self.assertEqual(cache.get_outdoor_state()["temperature_out"], 26.0)


class TestMoldPredictor(unittest.TestCase):
    def test_missing_models_raises_file_not_found(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(FileNotFoundError):
                MoldPredictor(model_dir=Path(tmpdir))

    def test_predict_with_trained_models(self):
        predictor = MoldPredictor()
        risk, ssl = predictor.predict(26.0, 50.0, 26.0, 300.0, 0.0)
        self.assertIn(risk, (0, 1, 2))
        self.assertGreaterEqual(ssl, 0.5)

        danger_risk, danger_ssl = predictor.predict(35.0, 88.0, 39.0, 2200.0, 0.5)
        self.assertEqual(danger_risk, 2)
        self.assertLess(danger_ssl, ssl)


class TestAIController(unittest.TestCase):
    def test_evaluate_overheat_guard_and_fan_recommendation(self):
        cmd_mgr = MagicMock()
        dispatcher = MagicMock()
        controller = AIController(command_manager=cmd_mgr, dispatcher=dispatcher, fan_cooldown_s=0)

        outdoor = OutdoorTelemetry(
            device_id="outdoor-01",
            timestamp="2026-12-17T10:00:00Z",
            temperature_out=25.0,
            humidity_out=45.0,
        )
        controller.on_telemetry({"telemetry": outdoor})

        grain_hot = GrainTelemetry(
            device_id="grain-01",
            timestamp="2026-12-17T10:00:05Z",
            temperature=41.0,
            humidity=65.0,
            temperature_object=42.0,
            air_quality=600.0,
            fan_status="OFF",
        )
        controller.on_telemetry({"telemetry": grain_hot})

        res = controller.latest_results["grain-01"]
        self.assertEqual(res.mold_risk_level, 2)
        self.assertEqual(res.mold_risk_label, "DANGER")
        self.assertLessEqual(res.ssl_days, 3.0)
        self.assertTrue(res.fan_recommended)
        self.assertEqual(cmd_mgr.send_command.call_count, 2)
        dispatcher.dispatch.assert_called()


if __name__ == "__main__":
    unittest.main()
