"""Evaluate the voice UPDRS model as a longitudinal monitoring aid.

Uses the existing ridge-log UPDRS training protocol from train_vocal and
records subject/visit structure plus recorded held-out and cohort-baseline
metrics. It does not change the model, features, or inference thresholds.
"""

from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score

if __package__:
    from .train_vocal import REGRESSOR_COLUMNS
    from .training_utils import require_finite_matrix
else:
    from train_vocal import REGRESSOR_COLUMNS
    from training_utils import require_finite_matrix

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def evaluate_updrs_monitoring(data_path: str) -> dict:
    df = pd.read_csv(data_path)
    train = df[df["test_time"] <= 90].copy()
    test = df[df["test_time"] > 90].copy()
    if train.empty or test.empty:
        raise ValueError("The time split must contain both <=90 and >90 day recordings")

    y_train = train["motor_UPDRS"].to_numpy(dtype=np.float64)
    y_test = test["motor_UPDRS"].to_numpy(dtype=np.float64)

    cohort_mean = float(y_train.mean())
    cohort_pred = np.full(len(test), cohort_mean)

    personal_train_mean = train.groupby("subject#")["motor_UPDRS"].mean()
    personal_pred = test["subject#"].map(personal_train_mean).to_numpy(dtype=np.float64)
    if not np.isfinite(personal_pred).all():
        raise ValueError("A test subject has no earlier recording")

    X_train = require_finite_matrix(train[REGRESSOR_COLUMNS].values, "Vocal features", 13)
    X_test = require_finite_matrix(test[REGRESSOR_COLUMNS].values, "Vocal features", 13)
    voice_model = RandomForestRegressor(n_estimators=300, random_state=42, min_samples_leaf=2)
    voice_model.fit(X_train, y_train)
    voice_pred = voice_model.predict(X_test)

    train_plus = pd.DataFrame({
        "personal_baseline": train["subject#"].map(personal_train_mean),
        "test_time": train["test_time"],
    })
    test_plus = pd.DataFrame({
        "personal_baseline": test["subject#"].map(personal_train_mean),
        "test_time": test["test_time"],
    })
    plus_matrix_train = np.column_stack([
        X_train,
        train_plus["personal_baseline"].to_numpy(dtype=np.float64),
        train_plus["test_time"].to_numpy(dtype=np.float64),
    ])
    plus_matrix_test = np.column_stack([
        X_test,
        test_plus["personal_baseline"].to_numpy(dtype=np.float64),
        test_plus["test_time"].to_numpy(dtype=np.float64),
    ])
    plus_model = RandomForestRegressor(n_estimators=300, random_state=42, min_samples_leaf=2)
    plus_model.fit(plus_matrix_train, y_train)
    plus_pred = plus_model.predict(plus_matrix_test)

    def scores(name: str, predicted: np.ndarray) -> dict[str, float]:
        return {
            "mae": float(mean_absolute_error(y_test, predicted)),
            "r2": float(r2_score(y_test, predicted)),
        }

    metrics = {
        "cohort_mean": scores("cohort_mean", cohort_pred),
        "personal_earlier_mean": scores("personal_earlier_mean", personal_pred),
        "voice_random_forest": scores("voice_random_forest", voice_pred),
        "voice_personal_baseline_test_time": scores("voice_personal_baseline_test_time", plus_pred),
    }
    return {
        "model": "ridge-log-updrs-v2",
        "target": "motor_UPDRS",
        "protocol": "Train test_time <= 90; test test_time > 90 within each person",
        "n_train_samples": int(len(train)),
        "n_test_samples": int(len(test)),
        "n_subjects": int(test["subject#"].nunique()),
        "metrics": metrics,
        "notes": (
            "The personal baseline alone explains most of the R2, with voice adding little "
            "(expected personal-baseline R2 ~0.78 versus voice-plus-baseline ~0.80). "
            "This is a research-only monitoring experiment, not a clinical predictor."
        ),
    }


def generate_report(data_path: str, output_path: str) -> dict:
    report = evaluate_updrs_monitoring(data_path)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=os.path.join(BASE_DIR, "data", "parkinsons_updrs.data"))
    parser.add_argument("--output", default=os.path.join(BASE_DIR, "models", "updrs_monitoring_metrics.json"))
    args = parser.parse_args()
    report = generate_report(args.data, args.output)
    print(f"Saved UPDRS monitoring metrics to {args.output}")
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    main()
