"""The side panel: which tools ran, what they returned, and which clauses were used."""

import streamlit as st

from ui.components.words import done_label

STATUS_ICON = {
    "OK": ":material/check_circle:",
    "ERROR": ":material/error:",
    "WAITING": ":material/front_hand:",
    "DECLINED": ":material/block:",
}


def _summary(step: dict) -> str:
    output, tool = step["output"], step["tool"]
    if "error" in output:
        return output["error"]["message"]
    if tool == "get_employee":
        return f"{output['name']}, {output['role']} in {output['department']}."
    if tool == "get_leave_balance":
        return f"{output['annual']['remaining']} annual, {output['sick']['remaining']} sick and " \
               f"{output['casual']['remaining']} casual days left."  # fmt: skip
    if tool == "get_department_metrics":
        return f"{output['headcount']} people, {output['turnover_rate_12m']:.1%} turnover in 12 months."
    if tool == "predict_attrition_risk":
        return f"{output['score']:.0%}, {output['level'].lower()} risk. Model {output['model_version']}."
    if tool == "search_hr_policy":
        found = ", ".join(p["source_id"] for p in output["passages"])
        return f"Found {found}." if found else "Nothing in the handbook covers this."
    if tool == "submit_leave_request":
        return "Balance and dates are fine. Nothing saved at this step."
    if step["status"] == "DECLINED":
        return "Not confirmed, so nothing was saved."
    return f"Saved as {output['request_id']}."


def steps_and_sources(turn: dict) -> None:
    with st.container(key="panel"):
        st.markdown("### How this answer was made")
        if not turn["trace"]:
            st.write("No records or policies were needed for this answer.")
        for number, step in enumerate(turn["trace"], start=1):
            label = "Leave request not saved" if step["status"] == "DECLINED" else done_label(step["tool"])
            if step["tool"] == "search_hr_policy":
                label += f": {step['input'].get('question', '')[:60]}"
            with st.expander(f"{number}. {label}", icon=STATUS_ICON[step["status"]]):
                st.write(_summary(step))
                st.html(f'<p class="step-meta">Tool <strong>{step["tool"]}</strong>, {step["ms"]} ms</p>')
                st.caption("Sent")
                st.json(step["input"], expanded=True)
                st.caption("Returned")
                st.json(step["output"], expanded=1)

        if turn["citations"]:
            st.markdown("### Handbook clauses used")
            for passage in turn["citations"]:
                title = passage["section_title"].split(": ")[-1]
                with st.expander(f"{passage['source_id']}  {title}", icon=":material/menu_book:"):
                    st.write(passage["text"])
                    st.caption(
                        f"{passage['doc_title']}, section {passage['section_number']}, version {passage['version']}"
                    )

        usage = turn["usage"]
        tokens = usage["input_tokens"] + usage["output_tokens"]
        st.html(
            f'<p class="step-meta">{turn["engine"]}: {usage["model_calls"]} planning step{"" if usage["model_calls"] == 1 else "s"}'
            + (f", {tokens:,} tokens" if tokens else "")
            + f". Total {(usage['model_ms'] + usage['tool_ms']) / 1000:.1f} s.</p>"
        )
