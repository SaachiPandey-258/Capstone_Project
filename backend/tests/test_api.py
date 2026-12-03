import json
import io
import wave
import joblib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from backend import app as api
from scripts.feature_contract import SPECTRAL_FEATURE_COLUMNS, VOICE_FEATURE_COLUMNS
from scripts.phone_gait_features import PHONE_GAIT_COLUMNS


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATA_DIR", tmp_path / "db")
    monkeypatch.setattr(api, "DATABASE", tmp_path / "db" / "portal.sqlite3")
    monkeypatch.setattr(api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(api, "MODEL_ARTIFACTS_DIR", tmp_path / "models")
    with TestClient(api.app) as test_client:
        yield test_client


def create_account(client, email="person@example.org"):
    response = client.post(
        "/api/auth/register", json={"email": email, "password": "safe-password"}
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def voice_file():
    return ("voice.webm", b"\x1aE\xdf\xa3sample-audio", "audio/webm")


def wav_voice_file():
    sample_rate = 16_000
    time = np.arange(sample_rate * 5) / sample_rate
    samples = (0.2 * np.sin(2 * np.pi * 180 * time) * 32767).astype("<i2")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(samples.tobytes())
    return ("voice.wav", output.getvalue(), "audio/wav")


def phone_gait_csv():
    rows = [",".join(PHONE_GAIT_COLUMNS)]
    rows.extend(f"{index * 20},0.1,0.2,9.81" for index in range(251))
    return ("phone-gait.csv", "\n".join(rows).encode(), "text/csv")


def write_voice_artifact(directory):
    directory.mkdir(parents=True, exist_ok=True)
    features = np.arange(64, dtype=np.float64).reshape(4, 16)
    praat = features[:, :13]
    model = make_pipeline(StandardScaler(), Ridge()).fit(praat, np.arange(4, dtype=np.float64))
    joblib.dump({
        "model": model,
        "feature_columns": list(VOICE_FEATURE_COLUMNS[:13]),
        "feature_min": praat.min(axis=0).tolist(),
        "feature_max": praat.max(axis=0).tolist(),
        "metadata": {
            "model_version": "ridge-log-updrs-v2",
            "target": "motor_UPDRS",
            "mae": 7.0,
        },
    }, directory / "updrs_regressor.pkl")
    return features


def test_registration_login_and_expired_or_missing_session(client):
    token = create_account(client)
    assert client.get("/api/auth/me", headers=auth(token)).json()["email"] == "person@example.org"
    assert client.post(
        "/api/auth/login",
        json={"email": "PERSON@example.org", "password": "safe-password"},
    ).status_code == 200
    assert client.get("/api/dashboard").status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": "person@example.org", "password": "incorrect-password"},
    ).status_code == 401
    assert client.post(
        "/api/auth/register", json={"email": "person@example.org", "password": "another-password"}
    ).status_code == 409
    with api.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        indexes = {
            row["name"]
            for row in db.execute("PRAGMA index_list('assessments')").fetchall()
        }
    assert "idx_assessments_user_created" in indexes
    assert "idx_assessments_user_status_created" in indexes
    api.initialize_database()


def test_model_status_and_precomputed_inference_are_separate_from_audio_uploads(
    client, tmp_path
):
    token = create_account(client)
    missing = client.get("/api/models/status").json()
    assert missing["voice"] == {
        "artifact_available": False,
        "precomputed_features_supported": True,
        "raw_audio_inference_available": True,
        "reason": "Voice severity model artifact is unavailable.",
    }
    assert client.post(
        "/api/research/predict-voice-features",
        headers=auth(token),
        json={
            "feature_columns": list(VOICE_FEATURE_COLUMNS),
            "features": [0.0] * 16,
        },
    ).status_code == 503

    features = write_voice_artifact(tmp_path / "models")
    status = client.get("/api/models/status").json()
    assert status["voice"]["artifact_available"] is True
    assert status["voice"]["raw_audio_inference_available"] is True
    prediction = client.post(
        "/api/research/predict-voice-features",
        headers=auth(token),
        json={
            "feature_columns": list(VOICE_FEATURE_COLUMNS),
            "features": features[0].tolist(),
        },
    )
    assert prediction.status_code == 200, prediction.text
    assert prediction.json()["target"] == "motor_UPDRS"
    assert prediction.json()["is_diagnostic"] is False
    assert "not a diagnosis" in prediction.json()["notice"]
    assert client.post(
        "/api/research/predict-voice-features",
        headers=auth(token),
        json={
            "feature_columns": list(VOICE_FEATURE_COLUMNS),
            "features": [0.0] * 15,
        },
    ).status_code == 422
    assert client.post(
        "/api/research/predict-voice-features",
        headers=auth(token),
        json={
            "feature_columns": list(reversed(VOICE_FEATURE_COLUMNS)),
            "features": features[0].tolist(),
        },
    ).status_code == 422
    assert client.post(
        "/api/research/predict-voice-features",
        json={
            "feature_columns": list(VOICE_FEATURE_COLUMNS),
            "features": features[0].tolist(),
        },
    ).status_code == 401

    upload = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": voice_file()},
    )
    assert upload.status_code == 201
    assert upload.json()["status"] == "validation_required"
    assert upload.json()["result"] is None


def test_phone_gait_upload_requires_auth_consent_and_returns_no_score(client):
    token = create_account(client)
    assert client.post(
        "/api/gait/phone",
        data={"consent": "true"},
        files={"file": phone_gait_csv()},
    ).status_code == 401
    assert client.post(
        "/api/gait/phone",
        headers=auth(token),
        data={"consent": "false"},
        files={"file": phone_gait_csv()},
    ).status_code == 422
    response = client.post(
        "/api/gait/phone",
        headers=auth(token),
        data={"consent": "true"},
        files={"file": phone_gait_csv()},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["experimental"] is True
    assert body["scored"] is False
    assert body["probability"] is None
    assert body["features"]["sample_count"] == 251
    assert "no screening probability" in body["notice"].lower()
    assert not api.UPLOAD_DIR.exists()


def test_phone_gait_upload_rejects_non_csv_and_invalid_data(client):
    token = create_account(client)
    headers = auth(token)
    assert client.post(
        "/api/gait/phone",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("motion.txt", b"invalid", "text/plain")},
    ).status_code == 422
    response = client.post(
        "/api/gait/phone",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("motion.csv", b"bad,data\n1,2\n", "text/csv")},
    )
    assert response.status_code == 422


def test_assessment_is_persisted_without_fabricated_result(client):
    token = create_account(client)
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": voice_file()},
    )
    assert response.status_code == 201
    record = response.json()
    with api.connect() as db:
        owner_id = db.execute(
            "SELECT user_id FROM assessments WHERE id = ?", (record["id"],)
        ).fetchone()["user_id"]
    saved_file = api.UPLOAD_DIR / owner_id / f"{record['id']}-voice.webm"
    assert saved_file.read_bytes() == voice_file()[1]
    assert record["status"] == "validation_required"
    assert record["result"] is None
    assert record["consent_version"] == "v1"
    assert "feature validation required" in record["unavailable_reason"].lower()
    assert "no prediction or score" in record["unavailable_reason"].lower()
    assert client.get("/api/assessments", headers=auth(token)).json() == [record]
    assert client.get("/api/dashboard", headers=auth(token)).json()["assessment_count"] == 1
    assert client.get("/api/reports", headers=auth(token)).json() == []
    assert client.get(
        f"/api/reports/{record['id']}", headers=auth(token)
    ).status_code == 404
    other_token = create_account(client, "other@example.org")
    assert client.get("/api/dashboard", headers=auth(other_token)).json() == {
        "assessment_count": 0,
        "report_count": 0,
        "recent_assessments": [],
    }


def test_voice_wav_extracts_persists_features_and_report(client, tmp_path):
    token = create_account(client)
    write_voice_artifact(tmp_path / "models")
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": wav_voice_file()},
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["status"] == "completed"
    assert list(record["extracted_features"])[:16] == list(VOICE_FEATURE_COLUMNS)
    assert set(SPECTRAL_FEATURE_COLUMNS) <= set(record["extracted_features"])
    assert record["extraction_version"] == "audio-extractor-v4"
    assert record["quality"]["quality_status"] == "validated"
    assert record["result"]["is_diagnostic"] is False


def write_audio_screening_artifact(directory):
    from sklearn.ensemble import RandomForestClassifier

    directory.mkdir(parents=True, exist_ok=True)
    features = np.random.default_rng(0).normal(size=(8, len(SPECTRAL_FEATURE_COLUMNS)))
    model = RandomForestClassifier(n_estimators=5, random_state=0).fit(features, [0, 1] * 4)
    joblib.dump({
        "model": model,
        "feature_columns": list(SPECTRAL_FEATURE_COLUMNS),
        "feature_min": features.min(axis=0).tolist(),
        "feature_max": features.max(axis=0).tolist(),
        "metadata": {"model_version": "rf-spectral-pd-screen-v4", "low_threshold": 0.44, "high_threshold": 0.61},
    }, directory / "pd_audio_classifier.pkl")


def test_recorded_audio_uses_the_audio_screening_model(client, tmp_path):
    token = create_account(client)
    write_voice_artifact(tmp_path / "models")
    write_screening_artifact(tmp_path / "models")
    write_audio_screening_artifact(tmp_path / "models")
    status = client.get("/api/models/status").json()["screening"]
    assert status["artifact_available"] and status["audio_artifact_available"]
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": wav_voice_file()},
    )
    result = response.json()["result"]
    assert result["screening_model"] == "rf-spectral-pd-screen-v4"
    assert result["screening_tier"] in {"detected", "inconclusive", "not_detected"}
    assert result["pd_low_threshold"] == 0.44


def write_gait_screening_artifact(directory, fusion=None):
    from sklearn.linear_model import LogisticRegression as GaitModel
    from scripts.gait_features import GAIT_FEATURE_COLUMNS

    directory.mkdir(parents=True, exist_ok=True)
    features = np.random.default_rng(1).normal(1.0, 0.2, size=(8, len(GAIT_FEATURE_COLUMNS)))
    model = make_pipeline(StandardScaler(), GaitModel()).fit(features, [0, 1] * 4)
    if fusion is None:
        fusion = {"low_threshold": 0.4, "high_threshold": 0.6, "tier_rates": {"healthy_detected": 0.14}, "roc_auc": 0.84}
    joblib.dump({
        "model": model,
        "feature_columns": list(GAIT_FEATURE_COLUMNS),
        "feature_min": [0.0] * len(GAIT_FEATURE_COLUMNS),
        "feature_max": [1000.0] * len(GAIT_FEATURE_COLUMNS),
        "metadata": {
            "model_version": "svm-gait-pd-screen-v1", "low_threshold": 0.5, "high_threshold": 0.8,
            "fusion": {"logistic-pd-screen-v3": fusion, "rf-spectral-pd-screen-v4": fusion},
        },
    }, directory / "pd_gait_classifier.pkl")


def test_voice_and_gait_produce_one_combined_screening(client, tmp_path):
    import shutil
    from pathlib import Path as _Path

    repo = _Path(api.__file__).resolve().parent.parent
    models = tmp_path / "models"
    write_voice_artifact(models)
    features = write_screening_artifact(models)
    write_gait_screening_artifact(models)
    for name in ("fusion_model.pt", "fusion_vocal_scaler.joblib"):
        shutil.copy(repo / "models" / name, models / name)
    token = create_account(client)
    gait_file = repo / "data" / "gait-in-parkinsons-disease-1.0.0" / "GaPt03_01.txt"
    response = client.post(
        "/api/assessments/manual",
        headers=auth(token),
        data={
            "consent": "true", "modality": "voice_gait",
            "feature_columns": json.dumps(list(VOICE_FEATURE_COLUMNS)),
            "features": json.dumps(features[3].tolist()),
            "patient_name": "Test Participant",
        },
        files={"gait": ("GaPt03_01.txt", gait_file.read_bytes(), "text/plain")},
    )
    assert response.status_code == 201, response.text
    result = response.json()["result"]
    assert result["screening_basis"] == "voice_gait"
    assert result["screening_model"] == "late-fusion-mean-v1"
    voice, gait = result["voice_screening"], result["gait_screening"]
    assert result["pd_probability"] == pytest.approx((voice["probability"] + gait["probability"]) / 2)
    assert result["pd_low_threshold"] == 0.4 and result["pd_high_threshold"] == 0.6
    assert gait["model"] == "svm-gait-pd-screen-v1"
    assert result["gait_features"]["Stride time (s)"] > 0


def test_voice_and_gait_use_learned_log_odds_weights_when_present(client, tmp_path):
    import shutil
    from pathlib import Path as _Path

    from scripts import log_odds_fusion

    voice_calibration = {"slope": 1.3, "intercept": 0.1, "prior": 0.5}
    gait_calibration = {"slope": 0.9, "intercept": 0.8, "prior": 0.7}
    repo = _Path(api.__file__).resolve().parent.parent
    models = tmp_path / "models"
    write_voice_artifact(models)
    features = write_screening_artifact(models)
    write_gait_screening_artifact(models, fusion={
        "method": log_odds_fusion.METHOD, "voice_calibration": voice_calibration, "gait_calibration": gait_calibration,
        "low_threshold": 0.36, "high_threshold": 0.63, "tier_rates": {"healthy_detected": 0.146}, "roc_auc": 0.847,
    })
    for name in ("fusion_model.pt", "fusion_vocal_scaler.joblib"):
        shutil.copy(repo / "models" / name, models / name)
    token = create_account(client)
    gait_file = repo / "data" / "gait-in-parkinsons-disease-1.0.0" / "GaPt03_01.txt"
    response = client.post(
        "/api/assessments/manual",
        headers=auth(token),
        data={
            "consent": "true", "modality": "voice_gait",
            "feature_columns": json.dumps(list(VOICE_FEATURE_COLUMNS)),
            "features": json.dumps(features[3].tolist()),
            "patient_name": "Test Participant",
        },
        files={"gait": ("GaPt03_01.txt", gait_file.read_bytes(), "text/plain")},
    )
    assert response.status_code == 201, response.text
    result = response.json()["result"]
    assert result["screening_model"] == "late-fusion-logodds-v2"
    voice, gait = result["voice_screening"], result["gait_screening"]
    expected = float(log_odds_fusion.fuse(voice["probability"], gait["probability"], voice_calibration, gait_calibration))
    assert result["pd_probability"] == pytest.approx(expected)
    assert set(result["fusion_evidence"]) == {"voice", "gait", "components_disagree"}


def test_voice_gait_audio_completes_with_late_fusion_and_ridge_model(client, tmp_path):
    from pathlib import Path as _Path

    repo = _Path(api.__file__).resolve().parent.parent
    models = tmp_path / "models"
    write_voice_artifact(models)
    write_audio_screening_artifact(models)
    write_gait_screening_artifact(models)
    token = create_account(client)
    gait_file = repo / "data" / "gait-in-parkinsons-disease-1.0.0" / "GaPt03_01.txt"
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice_gait", "duration_seconds": "5"},
        files={
            "voice": wav_voice_file(),
            "gait": ("GaPt03_01.txt", gait_file.read_bytes(), "text/plain"),
        },
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["status"] == "completed"
    result = record["result"]
    assert result["screening_basis"] == "voice_gait"
    assert result["model"] == "ridge-log-updrs-v2"
    assert result["severity_reliable"] is False
    assert "no more accurate than predicting the average score" in result["severity_note"]


def test_register_with_optional_trimmed_name(client):
    named = client.post(
        "/api/auth/register",
        json={"email": "named@example.org", "password": "safe-password", "name": "  Asha Rao  "},
    )
    assert named.status_code == 201
    assert named.json()["user"]["name"] == "Asha Rao"

    blank = client.post(
        "/api/auth/register",
        json={"email": "fallback@example.org", "password": "safe-password", "name": "   "},
    )
    assert blank.status_code == 201
    assert blank.json()["user"]["name"] == "fallback"


def test_mostly_unvoiced_recording_is_rejected_without_a_score(client, tmp_path):
    token = create_account(client)
    write_voice_artifact(tmp_path / "models")
    sample_rate = 16_000
    rng = np.random.default_rng(0)
    samples = 0.01 * rng.standard_normal(sample_rate * 5)
    time = np.arange(int(sample_rate * 0.4)) / sample_rate
    samples[sample_rate:sample_rate + time.size] += 0.2 * np.sin(2 * np.pi * 150 * time)
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes((samples * 32767).astype("<i2").tobytes())
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": ("voice.wav", output.getvalue(), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["status"] == "validation_required"
    assert record["result"] is None
    assert "steady voice" in record["unavailable_reason"]


def test_manual_voice_features_persist_exploratory_report(client, tmp_path):
    token = create_account(client)
    write_voice_artifact(tmp_path / "models")
    response = client.post(
        "/api/assessments/manual",
        headers=auth(token),
        data={
            "consent": "true",
            "modality": "voice",
            "feature_columns": json.dumps(list(VOICE_FEATURE_COLUMNS)),
            "features": json.dumps([0.0] * 16),
        },
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["status"] == "completed"
    assert record["result"]["is_diagnostic"] is False
    assert "Exploratory research estimate" in record["result"]["summary"]
    assert client.get(f"/api/reports/{record['id']}", headers=auth(token)).json() == record


def write_screening_artifact(directory):
    directory.mkdir(parents=True, exist_ok=True)
    features = np.arange(64, dtype=np.float64).reshape(4, 16)
    screening = features[:, :13]
    model = make_pipeline(StandardScaler(), LogisticRegression()).fit(screening, [0, 0, 1, 1])
    joblib.dump({
        "model": model,
        "feature_columns": list(VOICE_FEATURE_COLUMNS[:13]),
        "feature_min": screening.min(axis=0).tolist(),
        "feature_max": screening.max(axis=0).tolist(),
        "metadata": {
            "model_version": "logistic-pd-screen-v3",
            "low_threshold": 0.35,
            "high_threshold": 0.7,
            "tier_rates": {"healthy_detected": 0.11},
        },
    }, directory / "pd_classifier.pkl")
    return features


def test_report_includes_patient_details_screening_and_severity(client, tmp_path):
    token = create_account(client)
    write_voice_artifact(tmp_path / "models")
    features = write_screening_artifact(tmp_path / "models")
    data = {
        "consent": "true",
        "modality": "voice",
        "feature_columns": json.dumps(list(VOICE_FEATURE_COLUMNS)),
        "features": json.dumps(features[3].tolist()),
        "patient_name": "  Asha Rao ",
        "patient_age": "64",
        "patient_sex": "female",
        "patient_location": "Mumbai, India",
    }
    response = client.post("/api/assessments/manual", headers=auth(token), data=data)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["patient"] == {
        "full_name": "Asha Rao", "age": 64, "sex": "female", "location": "Mumbai, India",
    }
    result = record["result"]
    assert result["screening_tier"] == "detected" and result["pd_detected"] is True
    assert 0.7 <= result["pd_probability"] <= 1
    assert result["pd_low_threshold"] == 0.35 and result["pd_high_threshold"] == 0.7
    assert result["screening_error_rates"] == {"healthy_detected": 0.11}
    assert result["severity_band"] == "Mild" and result["updrs_scale_max"] == 108
    assert result["prediction_mae"] == 7.0

    response = client.post(
        "/api/assessments/manual",
        headers=auth(token),
        data={**data, "features": json.dumps(features[0].tolist())},
    )
    assert response.json()["result"]["screening_tier"] == "not_detected"
    assert response.json()["result"]["pd_detected"] is False
    assert list(record["extracted_features"]) == list(VOICE_FEATURE_COLUMNS)

    response = client.post(
        "/api/assessments/manual", headers=auth(token), data={**data, "patient_age": "400"}
    )
    assert response.status_code == 422


def test_assessment_delete_removes_record_and_files_for_owner_only(client, tmp_path):
    owner = create_account(client)
    other = create_account(client, "other@example.org")
    write_voice_artifact(tmp_path / "models")
    record = client.post(
        "/api/assessments",
        headers=auth(owner),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": wav_voice_file()},
    ).json()
    uploads = list((tmp_path / "uploads").rglob(f"{record['id']}-*"))
    assert uploads
    assert client.delete(f"/api/assessments/{record['id']}", headers=auth(other)).status_code == 404
    assert client.delete(f"/api/assessments/{record['id']}", headers=auth(owner)).status_code == 204
    assert not any(path.exists() for path in uploads)
    assert client.get(f"/api/assessments/{record['id']}", headers=auth(owner)).status_code == 404
    assert client.delete(f"/api/assessments/{record['id']}", headers=auth(owner)).status_code == 404


def test_fusion_requires_gait_and_rejects_bad_duration_or_audio(client):
    token = create_account(client)
    base = {"consent": "true", "modality": "voice_gait", "duration_seconds": "5"}
    no_gait = client.post(
        "/api/assessments",
        headers=auth(token),
        data=base,
        files={"voice": voice_file()},
    )
    assert no_gait.status_code == 422
    too_short = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "2"},
        files={"voice": voice_file()},
    )
    assert too_short.status_code == 422
    wrong_content = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice", "duration_seconds": "5"},
        files={"voice": ("voice.webm", b"not audio", "audio/webm")},
    )
    assert wrong_content.status_code == 422


def test_gait_validation_is_required_for_fusion_and_scoped_to_owner(client):
    token = create_account(client)
    gait_rows = "\n".join(
        ",".join(str(float(column)) for column in range(19))
        for _ in range(200)
    ).encode()
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice_gait", "duration_seconds": "5"},
        files={
            "voice": wav_voice_file(),
            "gait": ("gait.csv", gait_rows, "text/csv"),
        },
    )
    assert response.status_code == 201
    assert response.json()["status"] == "unavailable"
    assert "artifact is unavailable" in response.json()["unavailable_reason"].lower()
    assert {item["kind"] for item in response.json()["files"]} == {"voice", "gait"}

    other_token = create_account(client, "other@example.org")
    assert client.get(
        f"/api/assessments/{response.json()['id']}", headers=auth(other_token)
    ).status_code == 404


def test_specialist_search_returns_real_provider_payload_and_requires_coordinate_pairs(
    client, monkeypatch
):
    token = create_account(client)
    providers = {
        "location": "Portland",
        "providers": [{
            "id": "node/123",
            "name": "Community Neurology",
            "listing_type": "Doctor / specialist",
            "address": None,
            "latitude": 45.5,
            "longitude": -122.6,
            "distance_km": 1.2,
            "website": None,
            "phone": None,
            "osm_url": "https://www.openstreetmap.org/node/123",
        }],
        "attribution": "© OpenStreetMap contributors",
    }
    calls = []

    def search(location, category, radius, latitude=None, longitude=None):
        calls.append((location, category, radius, latitude, longitude))
        return providers

    monkeypatch.setattr(api, "search_specialists", search)
    response = client.get(
        "/api/specialists?location=Portland&category=neurology&radius=25&latitude=45.5&longitude=-122.6",
        headers=auth(token),
    )
    assert response.status_code == 200
    assert response.json() == providers
    assert calls == [("Portland", "neurology", 25, 45.5, -122.6)]
    broad_search = client.get(
        "/api/specialists?location=Navi%20Mumbai&category=parkinsons-care&radius=250",
        headers=auth(token),
    )
    assert broad_search.status_code == 200
    assert calls[-1] == ("Navi Mumbai", "parkinsons-care", 250, None, None)
    mismatched_coordinates = client.get(
        "/api/specialists?location=Portland&category=neurology&radius=25&latitude=45.5",
        headers=auth(token),
    )
    assert mismatched_coordinates.status_code == 422
    oversized_radius = client.get(
        "/api/specialists?location=Portland&category=parkinsons-care&radius=501",
        headers=auth(token),
    )
    assert oversized_radius.status_code == 422


def test_specialist_search_surfaces_provider_failure_without_fake_results(
    client, monkeypatch
):
    token = create_account(client)

    def unavailable(*args, **kwargs):
        raise api.SpecialistServiceError("OpenStreetMap search is temporarily unavailable.")

    monkeypatch.setattr(api, "search_specialists", unavailable)
    response = client.get(
        "/api/specialists?location=Portland&category=neurology&radius=25",
        headers=auth(token),
    )
    assert response.status_code == 503
    assert response.json() == {
        "detail": "OpenStreetMap search is temporarily unavailable."
    }


def test_invalid_gait_file_does_not_create_an_assessment(client):
    token = create_account(client)
    response = client.post(
        "/api/assessments",
        headers=auth(token),
        data={"consent": "true", "modality": "voice_gait", "duration_seconds": "5"},
        files={
            "voice": voice_file(),
            "gait": ("gait.csv", b"not,a,numeric,dataset\n", "text/csv"),
        },
    )
    assert response.status_code == 422
    assert client.get("/api/assessments", headers=auth(token)).json() == []


def test_google_sign_in_reports_missing_configuration_without_faking_auth(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    response = client.post("/api/auth/google", json={"credential": "not-a-real-token"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Google sign-in is not configured."


def test_google_sign_in_verifies_credential_and_creates_a_local_session(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "portal-client-id")
    from google.oauth2 import id_token

    verified = []

    def verify(credential, request, audience):
        verified.append((credential, audience))
        return {
            "email": "google-user@example.org",
            "email_verified": True,
            "sub": "google-subject-1",
            "name": "Google User",
        }

    monkeypatch.setattr(id_token, "verify_oauth2_token", verify)
    response = client.post(
        "/api/auth/google", json={"credential": "signed-by-google"}
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "google-user@example.org"
    assert verified == [("signed-by-google", "portal-client-id")]
    assert client.get(
        "/api/auth/me", headers=auth(response.json()["access_token"])
    ).json()["id"] == response.json()["user"]["id"]
    with api.connect() as db:
        row = db.execute(
            "SELECT google_subject, password_hash FROM users WHERE email = ?",
            ("google-user@example.org",),
        ).fetchone()
    assert row["google_subject"] == "google-subject-1"
    assert row["password_hash"] is None


def test_google_subject_cannot_take_over_another_linked_account(client, monkeypatch):
    token = create_account(client)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "portal-client-id")
    from google.oauth2 import id_token

    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda credential, request, audience: {
            "email": "person@example.org",
            "email_verified": True,
            "sub": "different-google-subject",
        },
    )
    with api.connect() as db:
        db.execute(
            "UPDATE users SET google_subject = ? WHERE email = ?",
            ("original-google-subject", "person@example.org"),
        )
    response = client.post("/api/auth/google", json={"credential": "signed-by-test"})
    assert response.status_code == 409
    assert "different Google account" in response.json()["detail"]
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200
