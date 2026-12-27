"""The trained model file, its explanation and its fairness choices."""

import math

import joblib
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from ml.features import NAMES, from_ibm
from ml.predict import model_card, predict


@pytest.fixture
def profile(hr_api):
    return hr_api.get("/employees/EMP-1089").json()


def test_training_data_is_the_ibm_file(settings):
    data = pd.read_csv(settings.attrition_csv, encoding="utf-8-sig")
    assert data.shape == (1470, 35)
    assert (data["Attrition"] == "Yes").sum() == 237


def test_saved_card_matches_the_saved_model(settings):
    """Recalculate the published score from the files, so the README cannot drift from the truth."""
    data = pd.read_csv(settings.attrition_csv, encoding="utf-8-sig")
    left = (data["Attrition"] == "Yes").astype(int)
    _, test = train_test_split(range(len(data)), test_size=0.2, stratify=left, random_state=42)
    saved = joblib.load(settings.model_dir / "attrition.joblib")
    x = from_ibm(data, model_card()["salary_band_edges"]).iloc[test]
    score = roc_auc_score(left.iloc[test], saved["pipeline"].predict_proba(x)[:, 1])
    assert round(score, 3) == model_card()["test"]["roc_auc"]
    assert saved["version"] == model_card()["model_version"]


def test_sensitive_columns_are_not_features():
    assert not {"age", "gender", "marital_status"} & set(NAMES)


def test_reasons_add_up_to_the_score(profile, settings):
    result = predict(profile)
    intercept = joblib.load(settings.model_dir / "attrition.joblib")["pipeline"][1].intercept_[0]
    log_odds = intercept + sum(d.contribution for d in result.drivers)
    assert 1 / (1 + math.exp(-log_odds)) == pytest.approx(result.score, abs=0.002)
    sizes = [abs(d.contribution) for d in result.drivers]
    assert sizes == sorted(sizes, reverse=True)


def test_removing_overtime_lowers_the_score(profile):
    assert predict({**profile, "overtime": False}).score < predict(profile).score


def test_demo_employees_are_on_different_ends(profile, hr_api):
    assert predict(profile).level == "HIGH"
    assert predict(hr_api.get("/employees/EMP-1042").json()).level == "LOW"
