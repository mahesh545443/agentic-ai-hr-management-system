"""All departments side by side: a table with a bar in each cell."""

from html import escape

import streamlit as st

from ui import api_client

MEASURES = [
    ("headcount", "People", lambda v: f"{v}"),
    ("turnover_rate_12m", "Turnover, last 12 months", lambda v: f"{v:.1%}"),
    ("average_tenure_years", "Average time here", lambda v: f"{v} years"),
    ("average_performance_score", "Average performance", lambda v: f"{v} of 5"),
]

st.title("Departments")
rows = sorted(api_client.get("/departments"), key=lambda r: r["turnover_rate_12m"], reverse=True)
total, leavers = sum(r["headcount"] for r in rows), sum(r["leavers_12m"] for r in rows)
top = rows[0]
st.write(
    f"{total} people work here today and {leavers} left in the last 12 months. "
    f"{top['department']} has the highest turnover, at {top['turnover_rate_12m']:.1%}."
)
largest = {key: 5 if key == "average_performance_score" else max(r[key] for r in rows) or 1 for key, _, _ in MEASURES}
body = ""
for row in rows:
    cells = "".join(
        f'<td title="{escape(row["department"])}, {name.lower()}: {show(row[key])}">{show(row[key])}'
        f'<div class="bar" aria-hidden="true"><b style="width:{row[key] / largest[key] * 100:.0f}%"></b></div></td>'
        for key, name, show in MEASURES
    )
    body += f"<tr><td>{escape(row['department'])}</td>{cells}</tr>"
heads = "".join(f"<th scope='col'>{name}</th>" for _, name, _ in MEASURES)
st.html(
    f'<div class="scroll"><table class="grid"><thead><tr><th scope="col">Department</th>{heads}</tr></thead>'
    f"<tbody>{body}</tbody></table></div>"
    '<p class="caption">Turnover is the number of people who left in the last 12 months divided by the average '
    "headcount. In small teams one person changes it a lot.</p>"
)
