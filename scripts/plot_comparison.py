"""Generate a side-by-side comparison bar chart from completed model metrics.

The chart contains no embedded or synthetic metric values.  Every plotted
number is loaded from a model's metrics JSON artifact at generation time.
"""

from __future__ import annotations

import json
import os
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODEL_SOURCES = (
    ("baseline_rf_metrics.json", "Baseline RF\n(Vocal)"),
    ("updrs_regressor_metrics.json", "Ridge Log\n(Vocal)"),
    ("fusion_metrics.json", "Fusion CNN\n(Voice + Gait)"),
)


def _load_metrics(metrics_dir: str) -> list[tuple[str, dict[str, float]]]:
    entries: list[tuple[str, dict[str, float]]] = []
    for filename, label in MODEL_SOURCES:
        path = os.path.join(metrics_dir, filename)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                payload: dict[str, Any] = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        metrics = payload.get("metrics")
        if not isinstance(metrics, dict):
            continue
        if all(
            isinstance(metrics.get(key), (int, float)) and np.isfinite(metrics[key])
            for key in ("rmse", "mae", "r2")
        ):
            entries.append(
                (
                    label,
                    {
                        "rmse": float(metrics["rmse"]),
                        "mae": float(metrics["mae"]),
                        "r2": float(metrics["r2"]),
                    },
                )
            )
    return entries


def generate_comparison(metrics_dir: str, image_path: str) -> None:
    """Read real model metrics JSON files and save a 3-panel bar chart."""
    entries = _load_metrics(metrics_dir)
    if not entries:
        raise FileNotFoundError(
            f"No usable metrics JSON files found in {metrics_dir}."
        )

    labels = [label for label, _ in entries]
    metric_specs = (
        ("rmse", "RMSE (lower is better)"),
        ("mae", "MAE (lower is better)"),
        ("r2", "R² (subject-held-out)"),
    )
    colors = ["#4c78a8", "#72b7b2", "#e45756"][: len(entries)]

    fig, axes = plt.subplots(1, 3, figsize=(max(11, 4.2 * len(entries)), 5.2))
    fig.patch.set_facecolor("#ffffff")

    for ax, (key, title) in zip(axes, metric_specs):
        values = [metrics[key] for _, metrics in entries]
        x = np.arange(len(labels))
        bars = ax.bar(x, values, color=colors, width=0.52, edgecolor="#1b2b44", linewidth=0.6)
        ax.axhline(0.0, color="#1b2b44", linewidth=1.0)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=9)
        ax.set_title(title, fontsize=11, fontweight="bold", pad=10)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        min_v = min(0.0, min(values))
        max_v = max(0.0, max(values))
        span = max(max_v - min_v, 0.2)
        ax.set_ylim(min_v - 0.18 * span, max_v + 0.22 * span)

        for bar, val in zip(bars, values):
            offset = 0.03 * span if val >= 0 else -0.04 * span
            va = "bottom" if val >= 0 else "top"
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val + offset,
                f"{val:.3f}",
                ha="center",
                va=va,
                fontsize=9.5,
                fontweight="bold",
                color="#1b2b44",
            )

    fig.suptitle(
        "Subject-Held-Out UPDRS Model Comparison (From Recorded Metrics)",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    os.makedirs(os.path.dirname(os.path.abspath(image_path)), exist_ok=True)
    plt.savefig(image_path, dpi=150, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)


if __name__ == "__main__":
    default_metrics = os.path.join(BASE_DIR, "models")
    default_image = os.path.join(BASE_DIR, "model_comparison.png")
    generate_comparison(default_metrics, default_image)
    print(f"Saved comparison chart to {default_image}")
