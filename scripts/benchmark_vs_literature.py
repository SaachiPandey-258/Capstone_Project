"""Create a transparent project-versus-literature benchmark CSV.

Values are read from completed local metric artifacts where available.
Literature entries are bibliographic context, not result claims imported from
model artifacts. This script does not add a model or tune a threshold.
"""

from __future__ import annotations

import csv
import json
import os
from typing import Any

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _metrics(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle).get("metrics", {})


def generate_benchmark(models_dir: str, output_path: str) -> None:
    voice = _metrics(os.path.join(models_dir, "pd_classifier_metrics.json"))
    audio = _metrics(os.path.join(models_dir, "pd_audio_classifier_metrics.json"))
    gait = _metrics(os.path.join(models_dir, "pd_gait_classifier_metrics.json"))
    updrs = _metrics(os.path.join(models_dir, "updrs_regressor_metrics.json"))
    rows = [
        {
            "model_or_task": "Lab voice screening",
            "project_dataset": "Sakar + Little",
            "project_metric": "ROC-AUC",
            "project_value": voice.get("roc_auc", ""),
            "reference_metric": "Reported benchmark context",
            "reference_value": "varies by study",
            "reference": "Sakar et al. 2019 / Little et al. 2007",
            "caveat": "Different datasets, speakers, features and protocols; not a head-to-head comparison",
        },
        {
            "model_or_task": "Phone audio screening",
            "project_dataset": "Iyer et al. 2023",
            "project_metric": "ROC-AUC",
            "project_value": audio.get("roc_auc", ""),
            "reference_metric": "Not applicable",
            "reference_value": "",
            "reference": "Iyer et al. 2023",
            "caveat": "This project has no external clinical validation",
        },
        {
            "model_or_task": "Gait screening",
            "project_dataset": "PhysioNet Ga/Ju/Si",
            "project_metric": "Person-level ROC-AUC",
            "project_value": gait.get("roc_auc_person", ""),
            "reference_metric": "Recording/person heterogeneity",
            "reference_value": "",
            "reference": "Goldberger et al. 2000",
            "caveat": "Cross-study and per-person estimates are not directly comparable across cohorts",
        },
        {
            "model_or_task": "Motor UPDRS monitoring",
            "project_dataset": "Tsanas Parkinson telemonitoring",
            "project_metric": "MAE",
            "project_value": updrs.get("mae", ""),
            "reference_metric": "MAE",
            "reference_value": "8.8",
            "reference": "Tsanas et al. 2010",
            "caveat": "Subject-independent CV differs from reported internal protocols; MAE is ordinal-scale context only",
        },
    ]
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fieldnames = list(rows[0])
    with open(output_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    models_dir = os.path.join(BASE_DIR, "models")
    output_path = os.path.join(models_dir, "benchmark_vs_literature.csv")
    generate_benchmark(models_dir, output_path)
    print(f"Saved literature benchmark to {output_path}")


if __name__ == "__main__":
    main()
