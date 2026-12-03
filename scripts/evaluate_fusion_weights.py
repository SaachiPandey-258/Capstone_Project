"""Check the learned voice + gait fusion weights (writes models/fusion_weights_check.json).

Uses the same out-of-fold runs as training (audio voice model + gait model):
  * bootstrap 95% intervals for each model's slope (weight), resampling people;
  * learned log-odds rule vs plain average over 30 random voice/gait pairings;
  * disagreement examples showing each model's evidence and the fused result.
The pairings only evaluate; weights are always learned per model.

    python -m scripts.evaluate_fusion_weights
"""

import json
import os

import numpy as np
from sklearn.metrics import roc_auc_score

from scripts import log_odds_fusion
from scripts.train_gait_classifier import BASE_DIR, _audio_out_of_fold, _gait_out_of_fold, load_gait_data
from scripts.gait_features import GAIT_FEATURE_COLUMNS

BOOTSTRAP_DRAWS = 300
PAIRINGS = 30
PAIRS_PER_CLASS = 3000
EXAMPLES = [(0.8, 0.2), (0.2, 0.8), (0.9, 0.5), (0.5, 0.9), (0.7, 0.7), (0.3, 0.3)]


def bootstrap_slope(runs, y, groups, rng):
    unique = np.unique(groups)
    index = {g: np.flatnonzero(groups == g) for g in unique}
    slopes = []
    for _ in range(BOOTSTRAP_DRAWS):
        rows = np.concatenate([index[g] for g in rng.choice(unique, len(unique))])
        slopes.append(log_odds_fusion.fit_calibration(runs[:, rows], y[rows])["slope"])
    return [float(v) for v in np.percentile(slopes, [2.5, 97.5])]


def pair(voice_runs, voice_y, gait_runs, gait_y, rng):
    voice_p, gait_p, labels = [], [], []
    for label in (0, 1):
        voice_p.append(rng.choice(voice_runs[:, voice_y == label].ravel(), PAIRS_PER_CLASS))
        gait_p.append(rng.choice(gait_runs[:, gait_y == label].ravel(), PAIRS_PER_CLASS))
        labels.append(np.full(PAIRS_PER_CLASS, label))
    return map(np.concatenate, (voice_p, gait_p, labels))


def main():
    df = load_gait_data()
    gait_X = df[list(GAIT_FEATURE_COLUMNS)].to_numpy(dtype=np.float64)
    gait_y = df["status"].to_numpy(dtype=int)
    gait_groups = df["subject"].to_numpy()
    gait_runs = _gait_out_of_fold(gait_X, gait_y, gait_groups, 10)
    voice_runs, voice_y = _audio_out_of_fold(5)

    voice_calibration = log_odds_fusion.fit_calibration(voice_runs, voice_y)
    gait_calibration = log_odds_fusion.fit_calibration(gait_runs, gait_y)
    rng = np.random.default_rng(0)
    intervals = {
        "voice": bootstrap_slope(voice_runs, voice_y, np.arange(len(voice_y)), rng),
        "gait": bootstrap_slope(gait_runs, gait_y, gait_groups, rng),
    }

    differences = []
    for seed in range(PAIRINGS):
        voice_p, gait_p, labels = pair(voice_runs, voice_y, gait_runs, gait_y, np.random.default_rng(seed))
        learned = roc_auc_score(labels, log_odds_fusion.fuse(voice_p, gait_p, voice_calibration, gait_calibration))
        differences.append(learned - roc_auc_score(labels, (voice_p + gait_p) / 2))
    differences = np.array(differences)

    examples = [
        {
            "voice_probability": v,
            "gait_probability": g,
            "plain_average": (v + g) / 2,
            "voice_evidence": float(log_odds_fusion.evidence(v, voice_calibration)),
            "gait_evidence": float(log_odds_fusion.evidence(g, gait_calibration)),
            "fused_probability": float(log_odds_fusion.fuse(v, g, voice_calibration, gait_calibration)),
        }
        for v, g in EXAMPLES
    ]
    report = {
        "voice_model": "rf-spectral-pd-screen-v4",
        "voice_calibration": voice_calibration,
        "gait_calibration": gait_calibration,
        "slope_95_interval": intervals,
        "bootstrap": f"{BOOTSTRAP_DRAWS} draws; gait resamples people, voice resamples rows",
        "learned_minus_plain_average_auc": {
            "pairings": PAIRINGS,
            "pairs_per_class": PAIRS_PER_CLASS,
            "mean": float(differences.mean()),
            "min": float(differences.min()),
            "max": float(differences.max()),
            "learned_wins": int((differences > 0).sum()),
        },
        "disagreement_examples": examples,
        "caveat": "Pairings combine different people and assume voice and gait are independent given diagnosis.",
    }
    path = os.path.join(BASE_DIR, "models", "fusion_weights_check.json")
    with open(path, "w") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
