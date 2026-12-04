"""Descriptive features for experimental phone accelerometer CSV uploads.

These features summarize the captured signal only. They are not validated
biomarkers and must not be used to produce a screening score.
"""

from __future__ import annotations

import csv
import io

import numpy as np

PHONE_GAIT_COLUMNS = (
    "timestamp_ms",
    "acceleration_including_gravity_x_m_s2",
    "acceleration_including_gravity_y_m_s2",
    "acceleration_including_gravity_z_m_s2",
)
MAX_PHONE_GAIT_BYTES = 5 * 1024 * 1024
MIN_PHONE_GAIT_ROWS = 50
MIN_PHONE_GAIT_DURATION_SECONDS = 3.0
MAX_PHONE_GAIT_DURATION_SECONDS = 120.0
MAX_PHONE_GAIT_ROWS = 50_000


def phone_gait_features(contents: bytes) -> dict[str, float | int]:
    """Validate a phone-motion CSV and return unscored descriptive statistics."""
    if not contents:
        raise ValueError("CSV file is empty.")
    if len(contents) > MAX_PHONE_GAIT_BYTES:
        raise ValueError("CSV file exceeds the 5 MiB upload limit.")
    try:
        text = contents.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be valid UTF-8 text.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or tuple(name.strip() for name in reader.fieldnames) != PHONE_GAIT_COLUMNS:
        raise ValueError(
            "CSV must have timestamp_ms and the three acceleration_including_gravity "
            "axis columns in the documented order."
        )
    reader.fieldnames = [name.strip() for name in reader.fieldnames]

    samples: list[list[float]] = []
    for row in reader:
        if None in row:
            raise ValueError("CSV rows must contain exactly four values.")
        values = [row[column] for column in PHONE_GAIT_COLUMNS]
        if all(value is None or not value.strip() for value in values):
            continue
        if len(samples) >= MAX_PHONE_GAIT_ROWS:
            raise ValueError("CSV contains too many samples.")
        if any(value is None for value in values):
            raise ValueError("CSV rows must contain four numeric values.")
        try:
            samples.append([float(value) for value in values])
        except (TypeError, ValueError) as exc:
            raise ValueError("CSV rows must contain four numeric values.") from exc

    if len(samples) < MIN_PHONE_GAIT_ROWS:
        raise ValueError(f"CSV must contain at least {MIN_PHONE_GAIT_ROWS} samples.")
    data = np.asarray(samples, dtype=np.float64)
    if not np.isfinite(data).all():
        raise ValueError("CSV values must be finite numbers.")

    timestamps = data[:, 0]
    intervals = np.diff(timestamps)
    if np.any(intervals <= 0):
        raise ValueError("Sample timestamps must be strictly increasing.")
    duration = float((timestamps[-1] - timestamps[0]) / 1000)
    if not MIN_PHONE_GAIT_DURATION_SECONDS <= duration <= MAX_PHONE_GAIT_DURATION_SECONDS:
        raise ValueError("Recording duration must be between 3 and 120 seconds.")
    median_interval = float(np.median(intervals))
    if median_interval < 5 or median_interval > 1000:
        raise ValueError("Sample timestamps do not describe a supported sensor rate.")

    axes = data[:, 1:]
    magnitude = np.linalg.norm(axes, axis=1)
    jerk = np.diff(axes, axis=0) / (intervals[:, None] / 1000)
    return {
        "sample_count": int(len(data)),
        "duration_seconds": duration,
        "median_sample_rate_hz": float(1000 / median_interval),
        "acceleration_x_mean_m_s2": float(np.mean(axes[:, 0])),
        "acceleration_y_mean_m_s2": float(np.mean(axes[:, 1])),
        "acceleration_z_mean_m_s2": float(np.mean(axes[:, 2])),
        "acceleration_x_std_m_s2": float(np.std(axes[:, 0])),
        "acceleration_y_std_m_s2": float(np.std(axes[:, 1])),
        "acceleration_z_std_m_s2": float(np.std(axes[:, 2])),
        "magnitude_mean_m_s2": float(np.mean(magnitude)),
        "magnitude_std_m_s2": float(np.std(magnitude)),
        "jerk_rms_m_s3": float(np.sqrt(np.mean(np.square(jerk)))),
    }
