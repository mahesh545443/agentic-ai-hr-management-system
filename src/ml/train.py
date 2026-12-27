"""Train the attrition model, measure it on people it has never seen, and save it.

    python -m ml.train

Logistic regression is the model we ship, because each driver is exactly
coefficient x scaled value. Gradient boosting is trained beside it as a challenger and
would replace it only if cross-validation showed a clear gain (more than 0.02 ROC-AUC).
"""

import hashlib
import json

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import calibration_curve
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
    cross_val_predict,
    cross_val_score,
    train_test_split,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common.settings import get_settings
from ml.features import BY_NAME, NAMES, band_edges, from_ibm

SEED = 42


def risk_cutoffs(actual: np.ndarray, scores: np.ndarray) -> dict[str, float]:
    """Choose cut-offs from cross-validated training scores, never from the test set.

    HIGH starts where F1 (the balance of precision and recall) is best.
    MEDIUM starts at the highest score that still catches 75% of the people who left.
    """
    precision, recall, thresholds = precision_recall_curve(actual, scores)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-9)
    high = float(thresholds[np.argmax(f1[:-1])])
    medium = float(thresholds[recall[:-1] >= 0.75].max())
    return {"medium": round(min(medium, high * 0.9), 3), "high": round(high, 3)}


def main() -> None:
    settings = get_settings()
    raw = pd.read_csv(settings.attrition_csv, encoding="utf-8-sig")
    left = (raw["Attrition"] == "Yes").astype(int).to_numpy()
    train_rows, test_rows = train_test_split(np.arange(len(raw)), test_size=0.2, stratify=left, random_state=SEED)
    edges = band_edges(raw.loc[train_rows, "MonthlyIncome"])  # training rows only, no leakage
    x = from_ibm(raw, edges)
    x_train, x_test, y_train, y_test = x.iloc[train_rows], x.iloc[test_rows], left[train_rows], left[test_rows]

    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    challenger = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, random_state=SEED)
    folds = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=SEED)
    comparison = {}
    for name, candidate in {"logistic_regression": model, "gradient_boosting": challenger}.items():
        auc = cross_val_score(candidate, x_train, y_train, cv=folds, scoring="roc_auc", n_jobs=-1)
        comparison[name] = {"roc_auc_mean": round(auc.mean(), 3), "roc_auc_std": round(auc.std(), 3)}

    out_of_fold = cross_val_predict(
        model, x_train, y_train, method="predict_proba",
        cv=StratifiedKFold(5, shuffle=True, random_state=SEED),
    )[:, 1]  # fmt: skip
    cutoffs = risk_cutoffs(y_train, out_of_fold)

    model.fit(x_train, y_train)
    scores = model.predict_proba(x_test)[:, 1]
    actual_rate, predicted_rate = calibration_curve(y_test, scores, n_bins=5, strategy="quantile")

    def at(cutoff: float) -> dict:
        flagged = scores >= cutoff
        return {
            "flagged": int(flagged.sum()),
            "precision": round(precision_score(y_test, flagged), 3),
            "recall": round(recall_score(y_test, flagged), 3),
        }

    # We never train on these, but we check whether the scores still treat groups differently.
    test_people = raw.loc[test_rows]
    groups = {
        "Women": test_people["Gender"] == "Female",
        "Men": test_people["Gender"] == "Male",
        "Under 35": test_people["Age"] < 35,
        "35 and over": test_people["Age"] >= 35,
    }
    fairness = [
        {
            "group": name,
            "people": int(mask.sum()),
            "actually_left": round(float(y_test[mask.to_numpy()].mean()), 3),
            "flagged_high": round(float((scores[mask.to_numpy()] >= cutoffs["high"]).mean()), 3),
            "average_score": round(float(scores[mask.to_numpy()].mean()), 3),
        }
        for name, mask in groups.items()
    ]

    scaler, regression = model[0], model[1]
    data_hash = hashlib.md5(settings.attrition_csv.read_bytes()).hexdigest()
    params = {
        "features": NAMES,
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "coefficients": regression.coef_[0].tolist(),
        "intercept": float(regression.intercept_[0]),
    }
    version = "lr-" + hashlib.sha256(json.dumps(params).encode()).hexdigest()[:8]
    card = {
        "model_version": version,
        "algorithm": "Logistic regression on scaled features",
        "dataset": "IBM HR Analytics Employee Attrition (fictional people, 1,470 rows)",
        "dataset_md5": data_hash,
        "sklearn_version": sklearn.__version__,
        "rows": {"train": len(train_rows), "test": len(test_rows), "left_in_test": int(y_test.sum())},
        "base_rate": round(float(left.mean()), 3),
        "salary_band_edges": edges,
        "cutoffs": cutoffs,
        "cross_validation": comparison,
        "test": {
            "roc_auc": round(roc_auc_score(y_test, scores), 3),
            "pr_auc": round(average_precision_score(y_test, scores), 3),
            "brier": round(brier_score_loss(y_test, scores), 3),
            "at_high": at(cutoffs["high"]),
            "at_medium": at(cutoffs["medium"]),
        },
        "calibration": [
            {"predicted": round(float(p), 3), "actual": round(float(a), 3)}
            for p, a in zip(predicted_rate, actual_rate, strict=True)
        ],
        "fairness": fairness,
        "weights": [
            {"feature": n, "label": BY_NAME[n].label, "weight": round(float(w), 3)}
            for n, w in zip(NAMES, regression.coef_[0], strict=True)
        ],
    }
    settings.model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": model, "version": version, "cutoffs": cutoffs}, settings.model_dir / "attrition.joblib")
    (settings.model_dir / "model_card.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(card, indent=2))


if __name__ == "__main__":
    main()
