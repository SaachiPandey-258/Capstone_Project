"""Weighted log-odds (evidence) fusion of the voice and gait screening models.

Each model's out-of-fold probabilities (people it never saw) are used to learn a
calibration  logit P(PD | p) = slope * logit(p) + intercept.  The slope is the
model's weight. The model's own prior is removed, leaving its evidence for PD
(a log-likelihood ratio), and the evidence of the two models is added:
    p_combined = sigmoid(evidence_voice + evidence_gait)
Assumes voice and gait are independent given diagnosis. Only per-model
calibration is learned, never anything from paired voice+gait data.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

METHOD = "weighted_log_odds"
VERSION = "late-fusion-logodds-v2"
PROBABILITY_CLIP = 0.01  # a model outputting exactly 0 or 1 must not give infinite evidence


def logit(probability):
    p = np.clip(np.asarray(probability, dtype=np.float64), PROBABILITY_CLIP, 1.0 - PROBABILITY_CLIP)
    return np.log(p / (1.0 - p))


def sigmoid(value):
    return 1.0 / (1.0 + np.exp(-np.asarray(value, dtype=np.float64)))


def evidence(probability, calibration: Mapping[str, float]):
    prior = float(calibration["prior"])
    return (
        float(calibration["slope"]) * logit(probability)
        + float(calibration["intercept"])
        - np.log(prior / (1.0 - prior))
    )


def fuse(voice_probability, gait_probability, voice_calibration, gait_calibration):
    return sigmoid(evidence(voice_probability, voice_calibration) + evidence(gait_probability, gait_calibration))


def fit_calibration(out_of_fold_runs, labels) -> dict[str, float]:
    """out_of_fold_runs has shape (repeats, n); every row is a full pass of person-held-out predictions."""
    from sklearn.linear_model import LogisticRegression

    runs = np.atleast_2d(np.asarray(out_of_fold_runs, dtype=np.float64))
    labels = np.asarray(labels, dtype=int)
    x = logit(runs).reshape(-1, 1)
    y = np.tile(labels, (runs.shape[0], 1)).reshape(-1)
    fitted = LogisticRegression(C=1e6, max_iter=1000).fit(x, y)
    return {"slope": float(fitted.coef_[0, 0]), "intercept": float(fitted.intercept_[0]), "prior": float(labels.mean())}
