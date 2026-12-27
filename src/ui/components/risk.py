"""The attrition risk card: score, where it sits on the scale, and what pushed it."""

from html import escape

import streamlit as st

LEVEL_WORDS = {"HIGH": "High risk", "MEDIUM": "Medium risk", "LOW": "Low risk"}


def driver_rows(drivers: list[dict]) -> str:
    longest = max(abs(d["contribution"]) for d in drivers) or 1
    rows = ""
    for d in drivers:
        width = abs(d["contribution"]) / longest * 50
        side, words = ("up", "raises the score") if d["contribution"] > 0 else ("down", "lowers the score")
        rows += (
            f'<tr title="{escape(d["label"])}: {words} by {abs(d["contribution"]):.2f} log-odds">'
            f'<th scope="row">{escape(d["label"])}</th><td>{escape(d["value"])}</td>'
            f'<td class="axis"><div class="track" role="img" aria-label="{words}">'
            f'<b class="{side}" style="width:{width:.1f}%"></b></div></td></tr>'
        )
    return rows


def risk_card(prediction: dict, limit: int = 6) -> None:
    score, cut = prediction["score"] * 100, prediction["cutoffs"]
    medium, high, average = cut["medium"] * 100, cut["high"] * 100, prediction["average_rate"] * 100
    st.html(f"""
<section class="risk" aria-label="Attrition risk">
  <div class="risk-top"><span class="risk-score">{score:.0f}%</span>
    <span class="level {prediction["level"]}">{LEVEL_WORDS[prediction["level"]]}</span>
    <span>estimated chance of leaving</span></div>
  <div class="scale" role="img" aria-label="Score {score:.0f} percent. Medium starts at {medium:.0f}, high at {high:.0f}.">
    <span class="l" style="width:{medium}%"></span><span class="m" style="width:{high - medium}%"></span>
    <span class="h" style="width:{100 - high}%"></span><i style="left:{min(max(score, 1), 99)}%"></i>
    <small style="left:0">Low</small><small style="left:{high}%">High from {high:.0f}%</small></div>
  <table class="drivers"><thead><tr><th>Reason</th><th>Now</th><th class="axis">Lowers score / raises score</th></tr></thead>
  <tbody>{driver_rows(prediction["drivers"][:limit])}</tbody></table>
  <p class="caption">The average in the training data is {average:.0f}%. This is an estimate from a model trained on
  fictional data. Use it to start a supportive conversation, never to judge someone.</p>
</section>""")
