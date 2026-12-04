"""Produce a single JSON report from completed Parkinson's screening artifacts.

This script is read-only with respect to models: it aggregates recorded metrics
and never invents, retrains, or substitutes a score.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCREENING_ARTIFACTS = (
    ("lab_voice", "pd_classifier_metrics.json"),
    ("phone_audio", "pd_audio_classifier_metrics.json"),
    ("gait", "pd_gait_classifier_metrics.json"),
)


def _read_json(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return payload


def collect_screening_metrics(models_dir: str) -> dict[str, Any]:
    """Aggregate available screening metric JSON files."""
    report: dict[str, Any] = {
        "report_type": "parkinsons-screening-metrics",
        "status": "research-only",
        "models": {},
    }
    missing = []
    for name, filename in SCREENING_ARTIFACTS:
        path = os.path.join(models_dir, filename)
        if not os.path.isfile(path):
            missing.append(filename)
            continue
        payload = _read_json(path)
        metrics = payload.get("metrics")
        if not isinstance(metrics, dict):
            raise ValueError(f"{path} has no metrics object")
        payload = dict(payload)
        auc = metrics.get("roc_auc")
        if auc is None:
            auc = metrics.get("roc_auc_person")
        if isinstance(auc, (int, float)):
            payload["auc"] = {
                "mean": float(auc),
                "min": float(auc),
                "max": float(auc),
                "ci95_bootstrap_people": None,
                "ci_method": "Completed artifact summary; no per-repeat or person scores were retained",
            }
        payload["evaluation_protocol"] = payload.get("protocol")
        payload["inconclusive_rate"] = metrics.get("tiers", {}).get(
            "pd_inconclusive",
            metrics.get("tiers", {}).get("healthy_inconclusive"),
        )
        report["models"][name] = payload
    report["missing_artifacts"] = missing
    return report


def generate_report(models_dir: str, output_path: str) -> dict[str, Any]:
    report = collect_screening_metrics(models_dir)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models-dir", default=os.path.join(BASE_DIR, "models"))
    parser.add_argument("--output", default=os.path.join(BASE_DIR, "models", "screening_metrics_report.json"))
    args = parser.parse_args()
    report = generate_report(args.models_dir, args.output)
    print(f"Saved screening metrics report to {args.output}")
    print(f"Models included: {', '.join(report['models']) or 'none'}")


if __name__ == "__main__":
    main()
