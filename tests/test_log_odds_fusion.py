import unittest

import numpy as np

from scripts import log_odds_fusion
from scripts.inference import ModelNotReadyError, fuse_screenings

VOICE = {"slope": 1, "intercept": 0, "prior": 0.5}
GAIT = {"slope": 1, "intercept": 0, "prior": 0.7}  # calibrated to its own 70% base rate


def settings(**overrides):
    base = {
        "method": log_odds_fusion.METHOD,
        "voice_calibration": VOICE,
        "gait_calibration": GAIT,
        "low_threshold": 0.4,
        "high_threshold": 0.6,
        "tier_rates": {"healthy_detected": 0.14},
        "roc_auc": 0.85,
    }
    base.update(overrides)
    return base


def screen(voice_p, gait_p, fusion, voice_tier="inconclusive", gait_tier="inconclusive"):
    voice = {"model_version": "voice-v", "probability": voice_p, "tier": voice_tier}
    gait = {"probability": gait_p, "tier": gait_tier, "fusion": {"voice-v": fusion}}
    return fuse_screenings(voice, gait)


class LogOddsFusionTests(unittest.TestCase):
    def test_gait_at_its_prior_gives_no_evidence(self):
        self.assertAlmostEqual(float(log_odds_fusion.evidence(0.7, GAIT)), 0.0)
        self.assertAlmostEqual(float(log_odds_fusion.fuse(0.8, 0.7, VOICE, GAIT)), 0.8)
        self.assertAlmostEqual(float(log_odds_fusion.fuse(0.5, 0.7, VOICE, GAIT)), 0.5)

    def test_small_slope_has_less_say(self):
        weak = {"slope": 0.2, "intercept": 0, "prior": 0.5}
        strong = {"slope": 1, "intercept": 0, "prior": 0.5}
        self.assertGreater(float(log_odds_fusion.fuse(0.9, 0.1, strong, weak)), 0.5)
        self.assertLess(float(log_odds_fusion.fuse(0.9, 0.1, weak, strong)), 0.5)

    def test_agreeing_models_reinforce(self):
        self.assertGreater(float(log_odds_fusion.fuse(0.8, 0.85, VOICE, GAIT)), 0.8)
        self.assertLess(float(log_odds_fusion.fuse(0.2, 0.15, VOICE, GAIT)), 0.2)

    def test_extreme_probabilities_are_finite(self):
        for v, g in ((0.0, 1.0), (1.0, 1.0), (0.0, 0.0)):
            self.assertTrue(np.isfinite(log_odds_fusion.fuse(v, g, VOICE, GAIT)))

    def test_fit_calibration_slope(self):
        rng = np.random.default_rng(0)
        labels = rng.integers(0, 2, 4000)
        true_logit = np.where(labels == 1, 2.0, -2.0) + rng.normal(0, 1, 4000)
        under_confident = log_odds_fusion.sigmoid(true_logit / 3)
        self.assertGreater(log_odds_fusion.fit_calibration(under_confident, labels)["slope"], 1.5)
        useless = rng.uniform(0.05, 0.95, 4000)
        self.assertLess(abs(log_odds_fusion.fit_calibration(useless, labels)["slope"]), 0.15)
        self.assertAlmostEqual(log_odds_fusion.fit_calibration(useless, labels)["prior"], labels.mean())

    def test_fuse_screenings_uses_learned_weights(self):
        result = screen(0.9, 0.2, settings(), "detected", "not_detected")
        self.assertEqual(result["model_version"], "late-fusion-logodds-v2")
        self.assertAlmostEqual(result["probability"], float(log_odds_fusion.fuse(0.9, 0.2, VOICE, GAIT)))
        self.assertTrue(result["components_disagree"])
        self.assertAlmostEqual(result["voice_evidence"] + 0, float(log_odds_fusion.evidence(0.9, VOICE)))
        self.assertFalse(screen(0.9, 0.5, settings(), "detected", "inconclusive")["components_disagree"])

    def test_settings_without_method_use_plain_average(self):
        fusion = settings()
        del fusion["method"]
        result = screen(0.9, 0.2, fusion)
        self.assertEqual(result["model_version"], "late-fusion-mean-v1")
        self.assertAlmostEqual(result["probability"], 0.55)
        self.assertNotIn("voice_evidence", result)

    def test_missing_calibration_raises(self):
        fusion = settings()
        del fusion["gait_calibration"]
        with self.assertRaises(ModelNotReadyError):
            screen(0.9, 0.2, fusion)
        with self.assertRaises(ModelNotReadyError):
            screen(0.9, 0.2, settings(voice_calibration={"slope": 1, "intercept": 0}))


if __name__ == "__main__":
    unittest.main()
