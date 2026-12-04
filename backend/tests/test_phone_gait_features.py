import csv
import io

import numpy as np
import pytest

from scripts.phone_gait_features import (
    MAX_PHONE_GAIT_BYTES,
    PHONE_GAIT_COLUMNS,
    phone_gait_features,
)


def synthetic_phone_csv(duration_seconds=5, sample_rate_hz=50):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(PHONE_GAIT_COLUMNS)
    for index in range(duration_seconds * sample_rate_hz + 1):
        time_seconds = index / sample_rate_hz
        writer.writerow(
            [
                index * 1000 / sample_rate_hz,
                0.2 * np.sin(2 * np.pi * time_seconds),
                0.1 * np.cos(2 * np.pi * time_seconds),
                9.81 + 0.3 * np.sin(4 * np.pi * time_seconds),
            ]
        )
    return output.getvalue().encode()


def test_phone_gait_features_summarize_synthetic_motion_without_score():
    features = phone_gait_features(synthetic_phone_csv())

    assert features["sample_count"] == 251
    assert features["duration_seconds"] == pytest.approx(5)
    assert features["median_sample_rate_hz"] == pytest.approx(50)
    assert features["acceleration_x_std_m_s2"] > 0
    assert features["magnitude_mean_m_s2"] > 9
    assert features["jerk_rms_m_s3"] > 0
    assert all(np.isfinite(value) for value in features.values())


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (b"", "empty"),
        (b"timestamp_ms,wrong\n1,2\n", "must have"),
        (
            b"timestamp_ms,acceleration_including_gravity_x_m_s2,"
            b"acceleration_including_gravity_y_m_s2,"
            b"acceleration_including_gravity_z_m_s2\n"
            + b"100,1,2,3\n" * 50,
            "strictly increasing",
        ),
        (
            b"timestamp_ms,acceleration_including_gravity_x_m_s2,"
            b"acceleration_including_gravity_y_m_s2,"
            b"acceleration_including_gravity_z_m_s2\n"
            + b"not,a,number,row\n" * 50,
            "numeric",
        ),
        (
            b"timestamp_ms,acceleration_including_gravity_x_m_s2,"
            b"acceleration_including_gravity_y_m_s2,"
            b"acceleration_including_gravity_z_m_s2\n"
            + b"0,1,2,3,4\n" * 50,
            "exactly four values",
        ),
    ],
)
def test_phone_gait_features_reject_invalid_csv(contents, message):
    with pytest.raises(ValueError, match=message):
        phone_gait_features(contents)


def test_phone_gait_features_reject_short_recordings():
    with pytest.raises(ValueError, match="at least 50 samples"):
        phone_gait_features(synthetic_phone_csv(duration_seconds=0, sample_rate_hz=10))


def test_phone_gait_features_reject_too_short_duration_and_oversized_csv():
    with pytest.raises(ValueError, match="between 3 and 120 seconds"):
        phone_gait_features(synthetic_phone_csv(duration_seconds=2, sample_rate_hz=50))
    with pytest.raises(ValueError, match="5 MiB"):
        phone_gait_features(b"x" * (MAX_PHONE_GAIT_BYTES + 1))
