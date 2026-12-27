"""The one list of model features. Training, live profiles and explanations all use it.

Age, gender and marital status are in the IBM data but are deliberately not used.
"""

import json
from dataclasses import dataclass

import pandas as pd

LEVELS_1_TO_4 = {1: "low", 2: "medium", 3: "high", 4: "very high"}


@dataclass(frozen=True)
class Feature:
    name: str  # field in the employee profile
    column: str  # column in the IBM file
    label: str  # words shown to people


FEATURES = [
    Feature("overtime", "OverTime", "Works overtime"),
    Feature("job_satisfaction", "JobSatisfaction", "Job satisfaction"),
    Feature("environment_satisfaction", "EnvironmentSatisfaction", "Workplace satisfaction"),
    Feature("work_life_balance", "WorkLifeBalance", "Work-life balance"),
    Feature("business_travel", "BusinessTravel", "Business travel"),
    Feature("distance_from_home_km", "DistanceFromHome", "Distance from home"),
    Feature("tenure_years", "YearsAtCompany", "Years at the company"),
    Feature("years_since_promotion", "YearsSinceLastPromotion", "Years since promotion"),
    Feature("job_level", "JobLevel", "Job level"),
    Feature("salary_band", "MonthlyIncome", "Salary band"),
]
NAMES = [f.name for f in FEATURES]
BY_NAME = {f.name: f for f in FEATURES}

TRAVEL = {"NONE": 0, "RARE": 1, "FREQUENT": 2}
TRAVEL_IBM = {"Non-Travel": 0, "Travel_Rarely": 1, "Travel_Frequently": 2}
BANDS = ["A", "B", "C", "D", "E"]


def band_edges(monthly_income: pd.Series) -> list[float]:
    """Cut the training incomes into five equal-sized groups: band A is lowest, E highest."""
    return [float(monthly_income.quantile(q)) for q in (0.2, 0.4, 0.6, 0.8)]


def from_ibm(raw: pd.DataFrame, edges: list[float]) -> pd.DataFrame:
    """IBM columns -> model features.

    The IBM file gives no unit for DistanceFromHome. We read it as kilometres (assumption).
    """
    table = pd.DataFrame({f.name: raw[f.column] for f in FEATURES})
    table["overtime"] = (raw["OverTime"] == "Yes").astype(int)
    table["business_travel"] = raw["BusinessTravel"].map(TRAVEL_IBM)
    table["salary_band"] = sum((raw["MonthlyIncome"] > edge).astype(int) for edge in edges)
    return table.astype(float)


def from_profile(profile: dict) -> pd.DataFrame:
    """One HR API profile -> one row of model features."""
    row = {name: profile[name] for name in NAMES}
    row["overtime"] = int(row["overtime"])
    row["business_travel"] = TRAVEL[row["business_travel"]]
    row["salary_band"] = BANDS.index(row["salary_band"])
    return pd.DataFrame([row], columns=NAMES).astype(float)


def display_value(name: str, value) -> str:
    if name == "overtime":
        return "Yes" if value else "No"
    if name == "business_travel":
        return {"NONE": "None", "RARE": "Rare", "FREQUENT": "Frequent"}[value]
    if name in ("job_satisfaction", "environment_satisfaction", "work_life_balance"):
        return f"{value} of 4 ({LEVELS_1_TO_4[value]})"
    if name == "distance_from_home_km":
        return f"{value} km"
    return json.dumps(value).strip('"')
