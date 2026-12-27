"""Score one employee and explain the score."""

import json
from functools import lru_cache
from typing import Literal

import joblib
from pydantic import BaseModel

from common.settings import get_settings
from ml.features import BY_NAME, NAMES, display_value, from_profile


class Driver(BaseModel):
    feature: str
    label: str
    value: str
    contribution: float
    direction: Literal["RAISES", "LOWERS"]


class Prediction(BaseModel):
    score: float
    level: Literal["LOW", "MEDIUM", "HIGH"]
    cutoffs: dict[str, float]
    average_rate: float
    drivers: list[Driver]
    model_version: str


@lru_cache
def _load() -> dict:
    return joblib.load(get_settings().model_dir / "attrition.joblib")


@lru_cache
def model_card() -> dict:
    return json.loads((get_settings().model_dir / "model_card.json").read_text(encoding="utf-8"))


def predict(profile: dict) -> Prediction:
    saved = _load()
    scaler, regression = saved["pipeline"][0], saved["pipeline"][1]
    row = from_profile(profile)
    score = float(saved["pipeline"].predict_proba(row)[0, 1])

    # In logistic regression the log-odds are intercept + sum(coefficient * scaled value).
    # A scaled value of 0 is the average person, so each term is this person's distance from
    # average on one feature, and the terms add up exactly to the score.
    contributions = regression.coef_[0] * scaler.transform(row)[0]
    drivers = [
        Driver(
            feature=name,
            label=BY_NAME[name].label,
            value=display_value(name, profile[name]),
            contribution=round(float(c), 3),
            direction="RAISES" if c > 0 else "LOWERS",
        )
        for name, c in zip(NAMES, contributions, strict=True)
    ]
    drivers.sort(key=lambda d: abs(d.contribution), reverse=True)

    cutoffs = saved["cutoffs"]
    level = "HIGH" if score >= cutoffs["high"] else "MEDIUM" if score >= cutoffs["medium"] else "LOW"
    return Prediction(
        score=round(score, 4),
        level=level,
        cutoffs=cutoffs,
        average_rate=model_card()["base_rate"],
        drivers=drivers,
        model_version=saved["version"],
    )
