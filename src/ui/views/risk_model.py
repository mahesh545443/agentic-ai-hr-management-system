"""What the attrition model is, how well it does on unseen people, and its limits."""

import streamlit as st

from ui import api_client
from ui.components.risk import driver_rows
from ui.components.words import facts

card = api_client.get("/model")
test, high = card["test"], card["test"]["at_high"]
lr, gb = card["cross_validation"]["logistic_regression"], card["cross_validation"]["gradient_boosting"]

st.title("How the risk score works")
st.write(
    f"The model learned from {card['rows']['train']:,} fictional employees in the IBM HR attrition dataset. "
    f"It was then tested on {card['rows']['test']} others it had never seen, of whom {card['rows']['left_in_test']} left."
)
left, right = st.columns(2, gap="large")
with left:
    st.subheader("Results on unseen people")
    st.html(
        facts([
            ("Ranking quality (ROC-AUC)", f"{test['roc_auc']:.2f}"),
            ("People marked high risk", high["flagged"]),
            ("Of those, really left", f"{high['precision']:.0%}"),
            ("Leavers it caught as high", f"{high['recall']:.0%}"),
        ])
    )  # fmt: skip
    st.write(
        f"A ranking quality of 0.50 is a coin toss and 1.00 is perfect. The model is useful but far from certain: "
        f"about {1 - high['precision']:.0%} of the people it marks as high risk stayed."
    )
    st.subheader("Why this kind of model")
    st.write(
        f"Logistic regression scored {lr['roc_auc_mean']:.3f} in repeated cross-validation and gradient boosting scored "
        f"{gb['roc_auc_mean']:.3f}. The simpler model did at least as well, and its reasons can be read directly "
        "from its weights."
    )
with right:
    st.subheader("What moves the score")
    drivers = [
        {"label": w["label"], "value": f"{w['weight']:+.2f}", "contribution": w["weight"]}
        for w in sorted(card["weights"], key=lambda w: abs(w["weight"]), reverse=True)
    ]
    st.html(
        '<table class="drivers"><thead><tr><th>When this goes up</th><th>Weight</th>'
        f'<th class="axis">Lowers score / raises score</th></tr></thead><tbody>{driver_rows(drivers)}</tbody></table>'
    )

st.subheader("Does it treat groups differently?")
st.write("The model never sees age, gender or marital status. We still check its results on the unseen people.")
st.dataframe(
    [
        {
            "Group": g["group"],
            "People": g["people"],
            "Really left": f"{g['actually_left']:.1%}",
            "Marked high risk": f"{g['flagged_high']:.1%}",
            "Average score": f"{g['average_score']:.1%}",
        }
        for g in card["fairness"]
    ],
    hide_index=True,
)
st.subheader("Limits")
st.markdown(
    f"""
- The training people are fictional, so a score shows how the method works. It says nothing certain about a real person.
- Reasons describe what moved the score. They do not prove what causes someone to leave.
- The dataset does not say which unit it uses for distance from home. This app reads it as kilometres.
- Age and gender are left out of the model, but other facts can still carry traces of them. Keep checking the table above.

Model version {card["model_version"]}.
"""
)
